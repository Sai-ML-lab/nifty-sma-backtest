"""Event-driven backtest over 1-minute sessions.

The signal always comes from the index. What is traded is a setting:
  short_atm_option  bullish: sell the at-the-money put; bearish: sell the at-the-money call.
                    The strike is fixed at entry, and the option is bought back to exit.
  futures           bullish: buy; bearish: sell. Index prices stand in for futures prices.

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

from .costs import FUTURES, OPTIONS, CostModel
from .data import CALL, INDEX, PUT, STRIKE_STEP, Session
from .risk import DailyLoss, TradeLoss, TrailingStop

TICK = "tick"
MIN_PRICE = 0.05  # exchange tick size


@dataclass
class Trade:
    date: pd.Timestamp
    side: int  # market view: +1 bullish, -1 bearish
    kind: str  # index, call or put
    strike: float | None
    direction: int  # +1 bought, -1 sold
    qty: float
    entry_minute: int
    entry_price: float
    entry_reason: str
    index_entry: float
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
    stale_exit: bool = False  # closed at a carried-forward price: the option had no trade that minute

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
        if pos["instrument"] not in ("short_atm_option", "futures"):
            raise ValueError(f"unknown instrument: {pos['instrument']}")
        self.sell_options = pos["instrument"] == "short_atm_option"
        self.costs = CostModel(cfg["costs"]["enabled"], cfg["costs"]["brokerage_per_order"],
                               OPTIONS if self.sell_options else FUTURES)
        self.view = -1 if st["invert_signal"] else 1
        self.skipped_entries = 0  # wanted, but the option had no price
        r = cfg["risk"]
        self.trade_rule = TradeLoss(r["trade_loss"], self.capital, self.qty)
        self.daily_rule = DailyLoss(r["daily_loss"], self.capital, self.qty)
        self.trail = TrailingStop(r["trailing"])
        if r["trailing"]["basis"] not in ("index", "premium"):
            raise ValueError(f"unknown trailing basis: {r['trailing']['basis']}")
        self.trail_on_index = self.sell_options and r["trailing"]["basis"] == "index"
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

    def _enter(self, s: Session, side: int, i: int, reason: str) -> Trade | None:
        if self.sell_options:
            kind, direction = (PUT if side > 0 else CALL), -1
            strike = round(s.close[i - 1] / STRIKE_STEP) * STRIKE_STEP
        else:
            kind, direction, strike = INDEX, side, None
        px = s.candles(kind, strike)
        if px is None or (px[4] is not None and not px[4][i]):
            self.skipped_entries += 1
            return None
        self.px = px
        price = max(px[0][i] + direction * self.slip, MIN_PRICE)
        b, c = self.costs.order(direction, price, self.qty, s.date.date())
        self.trail.reset()
        self._exit_estimate = sum(self.costs.order(-direction, price, self.qty, s.date.date()))
        return Trade(s.date, side, kind, strike, direction, self.qty, i, price, reason, s.open[i],
                     slippage_points=abs(px[0][i] - price), brokerage=b, charges=c)

    def _exit(self, s: Session, t: Trade, i: int, raw: float, reason: str, level: float | None) -> None:
        t.exit_minute, t.exit_price = i, max(raw - t.direction * self.slip, MIN_PRICE)
        t.exit_reason, t.exit_level = reason, level
        t.points = t.direction * (t.exit_price - t.entry_price)
        t.slippage_points += abs(raw - t.exit_price)
        b, c = self.costs.order(-t.direction, t.exit_price, t.qty, s.date.date())
        t.brokerage += b
        t.charges += c
        t.trail_active = self.trail.level is not None
        if reason == self.trail.reason and self.trail_on_index:
            t.exit_level = None  # an index level cannot be compared with premium points
        t.stale_exit = self.px[4] is not None and not self.px[4][min(i, self.end_minute)]
        a, z = t.entry_minute, t.exit_minute
        up = max(self.px[1][a:z], default=t.entry_price) - t.entry_price
        down = min(self.px[2][a:z], default=t.entry_price) - t.entry_price
        best, worst = (up, down) if t.direction > 0 else (-down, -up)
        t.mfe, t.mae = max(best, t.points, 0.0), min(worst, t.points, 0.0)

    def _points(self, s: Session, t: Trade, price: float, index: float) -> tuple[float, float]:
        """Open gain on the traded instrument, and the gain the trailing stop looks at."""
        pts = t.direction * (price - t.entry_price)
        return pts, (t.side * (index - t.index_entry) if self.trail_on_index else pts)

    # ---- one day ------------------------------------------------------------------------------

    def run_day(self, s: Session) -> list[Trade]:
        trades: list[Trade] = []
        t: Trade | None = None
        realised = 0.0
        locked = False
        last_signal = s.prior_signal * self.view
        trade_rule, daily, trail = self.trade_rule, self.daily_rule, self.trail

        i = self.entry_minute
        while i <= self.end_minute:
            decision = None  # (reason, level)
            if t is not None:
                if i > t.entry_minute:
                    pts, trail_pts = self._points(s, t, self.px[3][i - 1], s.close[i - 1])
                    decision = self._scheduled(pts, trail_pts, i, realised, t)
                if decision is None and i == self.end_minute:
                    decision = ("day_end", None)

            flip_to = 0
            if i < self.end_minute and i % self.candle == 0:
                signal = s.signal.get(i, 0) * self.view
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
                self._exit(s, t, j, self.px[0][j], *decision)
                trades.append(t)
                realised += t.net
                locked = locked or self._locks(decision[0])
                t = None
            if (flip_to and t is None and not protective and not locked and j < self.end_minute
                    and not daily.breached(realised) and (i, flip_to) not in s.refused):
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

    def _scheduled(self, pts: float, trail_pts: float, i: int, realised: float, t: Trade):
        """Risk checks that run on a clock and see only the last traded price."""
        daily, trade_rule, trail = self.daily_rule, self.trade_rule, self.trail
        if _due(daily.cadence, i):
            level = daily.level(realised, self._open_charges(t))
            if pts <= level:
                return daily.reason, level
        if _due(trade_rule.cadence, i) and pts <= trade_rule.level:
            return trade_rule.reason, trade_rule.level
        # Test the existing stop before moving it.
        if _due(trail.trigger_cadence, i) and trail.level is not None and trail_pts <= trail.level:
            return trail.reason, trail.level
        if _due(trail.update_cadence, i):
            trail.update(trail_pts)
        return None

    def _walk(self, s: Session, t: Trade, i: int, realised: float):
        """Follow the assumed path inside minute i for rules on "tick"."""
        trail, px = self.trail, self.px
        path = self._path(px, i, t.direction)
        # A stop on index points watches the index, on a path that moves in step with the option's.
        index_path = self._path((s.open, s.high, s.low, s.close), i, t.side) if self.trail_on_index else path

        fixed = []
        if self.daily_rule.cadence == TICK:
            fixed.append((self.daily_rule.level(realised, self._open_charges(t)), self.daily_rule.reason))
        if self.trade_rule.cadence == TICK:
            fixed.append((self.trade_rule.level, self.trade_rule.reason))

        before = before_trail = price_before = 0.0
        for k, (price, index) in enumerate(zip(path, index_path)):
            pts, trail_pts = self._points(s, t, price, index)
            # (share of this leg travelled when the level is met, reason, level), in rule priority
            crossed = [((before - lv) / (before - pts) if k and before > lv else 0.0, why, lv)
                       for lv, why in fixed if pts <= lv]
            if trail.trigger_cadence == TICK and trail.level is not None and trail_pts <= trail.level:
                gone = before_trail - trail.level
                crossed.append((gone / (before_trail - trail_pts) if k and gone > 0 else 0.0, trail.reason, trail.level))
            if crossed and not (k == 0 and i == t.entry_minute):
                if k == 0:  # the open is already through: fill there
                    return price, *crossed[0][1:]
                share, reason, level = min(crossed, key=lambda x: x[0])  # ties keep rule priority
                return price_before + (price - price_before) * share, reason, level
            if trail.update_cadence == TICK:
                trail.update(trail_pts)
            before, before_trail, price_before = pts, trail_pts, price
        return None

    def _path(self, px, i: int, direction: int) -> tuple:
        o, h, l, c = px[0][i], px[1][i], px[2][i], px[3][i]
        return (o, l, h, c) if self.adverse_first == (direction > 0) else (o, h, l, c)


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
