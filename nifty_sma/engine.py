"""Event-driven backtest over 1-minute sessions.

Order of events at the start of minute i (everything known is from minutes < i):
  1. scheduled risk checks, on the last traded price
  2. day-end square-off
  3. SMA decision, if a 30-minute candle has just completed
An order decided here fills at the open of minute i (plus any configured delay), with slippage.
Then, for rules on "tick", the minute's own path is walked: open, one extreme, the other, close.

When several rules fire together: daily loss, trade loss, trailing stop, day end, SMA flip.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .costs import CostModel
from .data import Session
from .risk import DailyLoss, TradeLoss, TrailingStop

TICK = "tick"


@dataclass
class Trade:
    date: pd.Timestamp
    side: int
    qty: float
    entry_minute: int
    entry_price: float
    entry_reason: str
    exit_minute: int = -1
    exit_price: float = 0.0
    exit_reason: str = ""
    exit_level: float | None = None  # points at which the triggering rule was set
    points: float = 0.0  # after slippage, before charges
    slippage_points: float = 0.0
    brokerage: float = 0.0
    charges: float = 0.0
    mfe: float = 0.0  # best and worst points seen while open, from minute highs and lows
    mae: float = 0.0
    trail_active: bool = False

    @property
    def net(self) -> float:
        return self.points * self.qty - self.brokerage - self.charges


def minute_of(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m) - 555


def _due(cadence, i: int) -> bool:
    return cadence is not None and cadence != TICK and i % cadence == 0


class Engine:
    def __init__(self, cfg: dict):
        st, pos, ex = cfg["strategy"], cfg["position"], cfg["execution"]
        self.entry_minute = minute_of(st["entry_time"])
        self.end_minute = minute_of(st["square_off_time"])
        self.candle = st["candle_minutes"]
        self.after = {"trade_loss": st["after_trade_stop"], "trailing_stop": st["after_trailing_stop"]}
        for v in self.after.values():
            if v not in ("next_flip", "none"):
                raise ValueError(f"unknown re-entry policy: {v}")
        self.qty, self.capital = pos["quantity"], pos["capital"]
        self.delay = int(ex["delay_minutes"])
        self.slip = ex["slippage_points"]
        if ex["intrabar_path"] not in ("adverse_first", "favourable_first"):
            raise ValueError(f"unknown intrabar path: {ex['intrabar_path']}")
        self.adverse_first = ex["intrabar_path"] == "adverse_first"
        self.costs = CostModel(cfg["costs"]["enabled"], cfg["costs"]["brokerage_per_order"])
        r = cfg["risk"]
        self.trade_rule = TradeLoss(r["trade_loss"], self.capital, self.qty)
        self.daily_rule = DailyLoss(r["daily_loss"], self.capital, self.qty)
        self.trail = TrailingStop(r["trailing"])
        for c in (self.trade_rule.cadence, self.daily_rule.cadence,
                  self.trail.update_cadence, self.trail.trigger_cadence):
            if c is not None and c != TICK and not (isinstance(c, int) and c > 0):
                raise ValueError(f"cadence must be 'tick' or whole minutes, got {c!r}")
        self.any_tick = TICK in (self.trade_rule.cadence, self.daily_rule.cadence,
                                 self.trail.update_cadence, self.trail.trigger_cadence)

    def run(self, sessions: list[Session]) -> list[Trade]:
        out: list[Trade] = []
        for s in sessions:
            out.extend(self.run_day(s))
        return out

    # ---- orders -------------------------------------------------------------------------------

    def _enter(self, s: Session, side: int, i: int, reason: str) -> Trade:
        price = s.open[i] + side * self.slip
        b, c = self.costs.order(side, price, self.qty, s.date.date())
        self.trail.reset()
        self._exit_estimate = sum(self.costs.order(-side, price, self.qty, s.date.date()))
        return Trade(s.date, side, self.qty, i, price, reason, slippage_points=self.slip, brokerage=b, charges=c)

    def _exit(self, s: Session, t: Trade, i: int, raw: float, reason: str, level: float | None) -> None:
        t.exit_minute, t.exit_price = i, raw - t.side * self.slip
        t.exit_reason, t.exit_level = reason, level
        t.points = t.side * (t.exit_price - t.entry_price)
        t.slippage_points += self.slip
        b, c = self.costs.order(-t.side, t.exit_price, t.qty, s.date.date())
        t.brokerage += b
        t.charges += c
        t.trail_active = self.trail.level is not None
        self._excursions(s, t)

    @staticmethod
    def _excursions(s: Session, t: Trade) -> None:
        a, b = t.entry_minute, t.exit_minute
        hi, lo = max(s.high[a:b], default=t.entry_price), min(s.low[a:b], default=t.entry_price)
        up, down = hi - t.entry_price, lo - t.entry_price
        best, worst = (up, down) if t.side > 0 else (-down, -up)
        t.mfe, t.mae = max(best, t.points, 0.0), min(worst, t.points, 0.0)

    # ---- one day ------------------------------------------------------------------------------

    def run_day(self, s: Session) -> list[Trade]:
        trades: list[Trade] = []
        t: Trade | None = None
        realised = 0.0
        locked = False
        last_signal = s.prior_signal
        trade_rule, daily, trail = self.trade_rule, self.daily_rule, self.trail

        i = self.entry_minute
        while i <= self.end_minute:
            decision = None  # (reason, level)
            if t is not None:
                last = s.close[i - 1]
                pts = t.side * (last - t.entry_price)
                if i > t.entry_minute:
                    decision = self._scheduled(pts, i, realised, t)
                if decision is None and i == self.end_minute:
                    decision = ("day_end", None)

            flip_to = 0
            if i < self.end_minute and i % self.candle == 0:
                signal = s.signal.get(i, 0)
                if i == self.entry_minute:
                    # A position is expected every day: an exact tie falls back to the last known side.
                    flip_to = signal or last_signal
                elif signal and signal != last_signal:
                    flip_to = signal
                last_signal = signal or last_signal
                # An open position is judged against the candle itself, not only against a fresh cross.
                if t is not None and decision is None and signal == -t.side:
                    decision, flip_to = ("sma_flip", None), signal

            protective = decision is not None and decision[0] not in ("sma_flip", "day_end")
            j = min(i + self.delay, self.end_minute)
            if decision is not None and t is not None:
                self._exit(s, t, j, s.open[j], *decision)
                trades.append(t)
                realised += t.net
                locked = locked or self._locks(decision[0])
                t = None
            if (flip_to and t is None and not protective and not locked and j < self.end_minute
                    and not daily.breached(realised)):
                t = self._enter(s, flip_to, j, "initial" if i == self.entry_minute else "sma_flip")
            if i == self.end_minute:
                break
            i = j  # minutes spent waiting for a fill are not monitored

            if t is not None and self.any_tick:
                hit = self._walk(s, t, i, realised)
                if hit is not None:
                    raw, reason, level = hit
                    self._exit(s, t, i + 1, raw, reason, level)
                    trades.append(t)
                    realised += t.net
                    locked = locked or self._locks(reason)
                    t = None
            i += 1
        return trades

    def _locks(self, reason: str) -> bool:
        return reason == "daily_loss" or self.after.get(reason) == "none"

    def _open_charges(self, t: Trade) -> float:
        return t.brokerage + t.charges + self._exit_estimate

    def _scheduled(self, pts: float, i: int, realised: float, t: Trade):
        """Risk checks that run on a clock and see only the last traded price."""
        daily, trade_rule, trail = self.daily_rule, self.trade_rule, self.trail
        if _due(daily.cadence, i):
            level = daily.level(realised, self._open_charges(t))
            if pts <= level:
                return daily.reason, level
        if _due(trade_rule.cadence, i) and pts <= trade_rule.level:
            return trade_rule.reason, trade_rule.level
        # Test the existing stop before moving it.
        if _due(trail.trigger_cadence, i) and trail.level is not None and pts <= trail.level:
            return trail.reason, trail.level
        if _due(trail.update_cadence, i):
            trail.update(pts)
        return None

    def _walk(self, s: Session, t: Trade, i: int, realised: float):
        """Follow the assumed path inside minute i for rules on "tick"."""
        trail = self.trail
        o, h, l, c = s.open[i], s.high[i], s.low[i], s.close[i]
        low_first = self.adverse_first == (t.side > 0)
        path = (o, l, h, c) if low_first else (o, h, l, c)

        fixed = []
        if self.daily_rule.cadence == TICK:
            fixed.append((self.daily_rule.level(realised, self._open_charges(t)), self.daily_rule.reason))
        if self.trade_rule.cadence == TICK:
            fixed.append((self.trade_rule.level, self.trade_rule.reason))

        for k, price in enumerate(path):
            pts = t.side * (price - t.entry_price)
            levels = fixed
            if trail.trigger_cadence == TICK and trail.level is not None:
                levels = fixed + [(trail.level, trail.reason)]
            crossed = [x for x in levels if pts <= x[0]]
            if crossed and not (k == 0 and i == t.entry_minute):
                if k == 0:
                    # The open is already through these levels: fill there, by rule priority.
                    level, reason = crossed[0]
                    return price, reason, level
                # On the way down the highest level is met first; ties keep rule priority.
                level, reason = max(crossed, key=lambda x: x[0])
                return t.entry_price + t.side * level, reason, level
            if trail.update_cadence == TICK:
                trail.update(pts)
        return None


def to_frame(trades: list[Trade]) -> pd.DataFrame:
    df = pd.DataFrame([{**t.__dict__, "net": t.net} for t in trades])
    if df.empty:
        return df
    base = df.date + pd.Timedelta(minutes=555)
    df["entry_time"] = base + pd.to_timedelta(df.entry_minute, unit="min")
    df["exit_time"] = base + pd.to_timedelta(df.exit_minute, unit="min")
    df["holding_minutes"] = df.exit_minute - df.entry_minute
    df["gross_points"] = df.points + df.slippage_points
    df["costs"] = df.brokerage + df.charges + df.slippage_points * df.qty
    return df
