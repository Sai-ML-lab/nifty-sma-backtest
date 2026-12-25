"""A compiled copy of the option-selling engine for wide searches, with extra rules the engine does not have.

`python research/fast.py` checks it against nifty_sma.engine trade by trade. It covers tick-level stops only. The rules
that the engine lacks (limit orders, targets, time stops, same-side re-entry, helper exits) are tested in
tests/test_fast.py and are used only to look for ideas.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numba as nb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nifty_sma import config, data  # noqa: E402
from nifty_sma.costs import GST, OPTIONS, SEBI, rate  # noqa: E402

LAKH = 1e5
NONE, FLIP, SAME = 0, 1, 2  # what may follow a stop: nothing, a fresh cross, or the same side again
DAY_END, SMA_FLIP, TRADE_LOSS, DAILY_LOSS, TRAIL, TARGET, HELPER, TIME = range(8)
REASONS = ("day_end", "sma_flip", "trade_loss", "daily_loss", "trailing_stop", "target", "helper_exit", "time_stop")


@dataclass(frozen=True)
class Rules:
    """Defaults are the refined version: config/refined.yaml."""

    entry: int = 60  # minutes after 09:15
    last_entry: int = 359
    end: int = 360
    offset: int = 0  # strikes in the money (+) or out of the money (-)
    stop: float = 0.01 * 3_200_000 / 1300  # points
    stop_share: float = 0.0  # if set, the stop is this share of the premium instead
    activation: float = 40.0  # 0 turns the trailing stop off
    lock: float = 28.0
    distance: float = 12.0
    early_at: float = 0.0  # an earlier step: once this far ahead, the stop moves to early_lock
    early_lock: float = 0.0
    target: float = 0.0
    after_stop: int = FLIP
    after_trail: int = FLIP
    cooldown: int = 0  # minutes before the same side may be sold again
    recheck: int = 0  # 1: a trade refused by the entry checks may still open at a later candle
    max_trades: int = 99
    daily_loss: float = 160_000.0
    daily_profit: float = 1e12
    time_stop: int = 0  # minutes after which a trade must be at least time_points ahead
    time_points: float = 0.0
    limit: float = 0.0  # sell this many points above the price at the signal, with no slippage
    limit_minutes: int = 0
    limit_then_market: int = 1
    slip: float = 0.5
    qty: float = 1300.0
    brokerage: float = 20.0
    adverse_first: int = 1

    def vector(self) -> np.ndarray:
        return np.array([float(getattr(self, f)) for f in self.__dataclass_fields__])


FIELD = {f: i for i, f in enumerate(Rules.__dataclass_fields__)}


@dataclass
class Market:
    dates: pd.DatetimeIndex
    index: np.ndarray  # day x minute x [open, high, low, close]
    paise: np.ndarray  # day x [put, call] x strike x minute x [open, high, low, close]; -1 before the first trade
    traded: np.ndarray  # day x [put, call] x strike x minute
    base: np.ndarray  # lowest strike of each day
    rates: np.ndarray  # day x [sell charge, buy charge], as a share of value; GST on brokerage is added separately
    minutes: pd.DataFrame


def load_market(folders=None, start="2021-11-17", end="2026-11-13", minutes=None) -> Market:
    cfg = config.load()
    folders = folders or [config.ROOT / cfg["data"]["options"]]
    if minutes is None:
        minutes = data.load_minutes(config.ROOT / cfg["data"]["root"])
        first = pd.Timestamp(start) - pd.Timedelta(days=120)
        minutes = minutes[(minutes.ts >= first) & (minutes.ts < pd.Timestamp(end) + pd.Timedelta(days=1))].reset_index(drop=True)
    sessions = data.between(data.build_sessions(minutes, 30, 22, 60), start, end)
    for f in folders:
        data.attach_options([s for s in sessions if s.options is None], f)
    return pack([s for s in sessions if s.options is not None], minutes)


def pack(sessions: list, minutes: pd.DataFrame) -> Market:
    span = max(int((s.options.strikes[-1] - s.options.strikes[0]) / 50) + 1 for s in sessions)
    n = len(sessions)
    paise = np.full((n, 2, span, 375, 4), -1, dtype=np.int32)
    traded = np.zeros((n, 2, span, 375), dtype=np.bool_)
    base, rates = np.zeros(n), np.zeros((n, 2))
    for i, s in enumerate(sessions):
        b = s.options
        base[i] = b.strikes[0]
        at = ((b.strikes - base[i]) / 50).round().astype(int)
        assert np.allclose(base[i] + at * 50, b.strikes)
        p = np.asarray(b.prices, dtype=float).round(2)[::-1]  # stored as [call, put]
        ok = np.isfinite(p[..., 3])
        last = np.maximum.accumulate(np.where(ok, np.arange(375), -1), axis=2)
        close = np.take_along_axis(p[..., 3], np.maximum(last, 0), axis=2)
        p = np.where(ok[..., None], p, close[..., None])
        q = np.where((last >= 0)[..., None], np.nan_to_num(p) * 100, -1)
        paise[i][:, at] = np.rint(q).astype(np.int32)
        traded[i][:, at] = ok
        on = s.date.date()
        common = (rate(OPTIONS["exchange"], on) + SEBI) * (1 + GST)
        rates[i] = common + rate(OPTIONS["stt_sell"], on), common + OPTIONS["stamp_buy"]
    index = np.array([np.column_stack([s.open, s.high, s.low, s.close]) for s in sessions])
    return Market(pd.DatetimeIndex([s.date for s in sessions]), index, paise, traded, base, rates, minutes)


def sma_signal(mk: Market, candle: int, period: int, band: float = 0.0, kind: str = "sma") -> tuple[np.ndarray, np.ndarray]:
    """Side at each candle end, and the last side before each day. With a band (% of price) the side only changes
    once price closes that far beyond the average."""
    c = data.candles(data.regular_days(mk.minutes), candle)
    mean = c.close.rolling(period).mean() if kind == "sma" else c.close.ewm(span=period, min_periods=period).mean()
    diff = (c.close - mean).round(6)
    side = np.sign(diff.where(diff.abs() > band / 100 * c.close, 0)).fillna(0).astype(int)
    if band:
        side = side.replace(0, np.nan).ffill().fillna(0).astype(int)
    return place(mk, c.day, c.end, side), previous(mk, c.day, side)


def place(mk: Market, day, end, value, dtype=np.int8) -> np.ndarray:
    out = np.zeros((len(mk.dates), 376), dtype=dtype)
    where = mk.dates.get_indexer(day)
    ok = where >= 0
    out[where[ok], np.asarray(end)[ok]] = np.asarray(value)[ok]
    return out


def previous(mk: Market, day, side) -> np.ndarray:
    last = pd.Series(np.asarray(side)).replace(0, np.nan).ffill().fillna(0).astype(int).groupby(np.asarray(day)).last()
    return last.shift().fillna(0).astype(int).reindex(mk.dates).fillna(0).to_numpy(np.int8)


@nb.njit(cache=True, nogil=True)
def simulate(index, paise, traded, base, rates, sig, prior, allow, leave, r, out):
    """Trades one configuration. Returns the number of trades; `out` gets one row each.

    sig: side at a candle end, 0 between candles. allow: [day, minute, bull/bear] entries that pass the checks.
    leave: side against which a position is closed without reversing (the helper signal).
    out: day, side, strike, entry minute, exit minute, entry price, exit price, reason, net, best points.
    """
    (entry, last_entry, end, offset, stop, stop_share, act, lock, dist, early_at, early_lock, target, after_stop,
     after_trail, cooldown, recheck, max_trades, day_loss, day_profit, time_stop, time_points, limit, limit_min,
     limit_market, slip, qty, brokerage, adverse) = r
    entry, last_entry, end = int(entry), int(last_entry), int(end)
    gst = 0.18
    n_out = 0
    spans = paise.shape[2]
    path = np.zeros(4)
    for d in range(index.shape[0]):
        realised, count, locked = 0.0, 0, False
        side = 0  # open position: +1 short put, -1 short call
        last = int(prior[d])
        for m in range(entry):
            if sig[d, m]:
                last = int(sig[d, m])
        ready_same = 0  # side that may be sold again at a later candle
        ready_from = 0
        waiting, wait_until, wait_price = 0, 0, 0.0  # a resting limit order
        price0 = level = estimate = open_charge = best = 0.0
        leg = k = i0 = 0
        i = entry
        while i <= end:
            reason, raw = -1, 0.0
            if side and i > i0:
                if i == end:
                    reason = DAY_END
            want = 0
            s = int(sig[d, i]) if i < 376 else 0
            if i < end:
                if i == entry:
                    want = s if s else last
                    if s:
                        last = s
                elif s:
                    if s != last:
                        want = s
                        ready_same = 0
                    last = s
                    if side and reason < 0 and s == -side:
                        reason, want = SMA_FLIP, s
                if side and reason < 0 and leave[d, i] == -side:
                    reason = HELPER
                    ready_same, ready_from = side, i + 1
                if side and reason < 0 and time_stop > 0 and i - i0 >= time_stop:
                    if price0 - paise[d, leg, k, i - 1, 3] / 100 < time_points:
                        reason = TIME
            if reason >= 0:
                raw = paise[d, leg, k, i if i < 375 else 374, 0 if i < 375 else 3] / 100
                n_out, realised = _close(out, n_out, d, side, base, k, i0, i, price0, raw, slip, reason, qty, brokerage,
                                         rates, gst, realised, best)
                side = 0
            if waiting:  # cancel a resting order when the signal turns
                if want and want != waiting:
                    waiting = 0
                elif i >= wait_until:
                    if limit_market > 0 and not want:
                        want = waiting
                    waiting = 0
                    ready_same = 0 if want else ready_same
                    if want:
                        want = 2 * want  # already checked: go straight to a market order
            if i >= end:
                break
            if side == 0 and not waiting and not want and ready_same and s == ready_same and i >= ready_from:
                want = ready_same
            open_ok = (side == 0 and want != 0 and not locked and i <= last_entry and count < max_trades
                       and realised > -day_loss and realised < day_profit)
            if open_ok:
                forced = want in (2, -2)
                w = 1 if want > 0 else -1
                if not forced and not allow[d, i, 0 if w > 0 else 1]:
                    if recheck > 0:
                        ready_same, ready_from = w, i + 1
                else:
                    leg_, k_ = 0 if w > 0 else 1, 0
                    atm = np.round(index[d, i - 1, 3] / 50) * 50
                    k_ = int(round((atm + w * offset * 50 - base[d]) / 50))
                    if 0 <= k_ < spans and traded[d, leg_, k_, i]:
                        px = paise[d, leg_, k_, i, 0] / 100
                        if limit > 0 and not forced:
                            waiting, wait_until, wait_price = w, i + int(limit_min), px + limit
                            leg, k = leg_, k_
                        else:
                            side, leg, k, i0 = w, leg_, k_, i
                            price0 = max(px - slip, 0.05)
                        ready_same = 0
            if waiting and side == 0:  # does the resting order fill in this minute?
                if paise[d, leg, k, i, 1] / 100 >= wait_price + 0.5 and traded[d, leg, k, i]:
                    side, i0, price0 = waiting, i, wait_price
                    waiting = 0
            if side:
                if i0 == i:
                    count += 1
                    best = 0.0
                    level = -1e9
                    v = price0 * qty
                    open_charge = brokerage + v * rates[d, 0] + gst * brokerage
                    estimate = brokerage + v * rates[d, 1] + gst * brokerage
                    limit_pts = -(stop_share * price0 if stop_share > 0 else stop)
                day_level = (open_charge + estimate - realised - day_loss) / qty
                o, h = paise[d, leg, k, i, 0] / 100, paise[d, leg, k, i, 1] / 100
                lo, c = paise[d, leg, k, i, 2] / 100, paise[d, leg, k, i, 3] / 100
                path[0], path[3] = o, c
                if adverse > 0:
                    path[1], path[2] = h, lo
                else:
                    path[1], path[2] = lo, h
                before = 0.0
                hit = -1
                for v_ in range(4):
                    p = path[v_]
                    pts = price0 - p
                    share, hit = 2.0, -1
                    lv = 0.0
                    if pts <= day_level:
                        x = (before - day_level) / (before - pts) if v_ and before > day_level else 0.0
                        if x < share:
                            share, hit, lv = x, DAILY_LOSS, day_level
                    if pts <= limit_pts:
                        x = (before - limit_pts) / (before - pts) if v_ and before > limit_pts else 0.0
                        if x < share:
                            share, hit, lv = x, TRADE_LOSS, limit_pts
                    if level > -1e8 and pts <= level:
                        x = (before - level) / (before - pts) if v_ and before - level > 0 else 0.0
                        if x < share:
                            share, hit, lv = x, TRAIL, level
                    if hit < 0 and target > 0 and pts >= target + 0.5 and not (v_ == 0 and i == i0):
                        hit = TARGET
                        raw = price0 - target - slip if v_ else p  # a resting buy order: cancels the slippage added on exit
                        break
                    if hit >= 0 and not (v_ == 0 and i == i0):
                        raw = p if v_ == 0 else path[v_ - 1] + (p - path[v_ - 1]) * share
                        break
                    hit = -1
                    if pts > best:
                        best = pts
                    if act > 0 and pts >= act:
                        level = max(level, lock, pts - dist)
                    if early_at > 0 and pts >= early_at:
                        level = max(level, early_lock)
                    before = pts
                if hit >= 0:
                    was = side
                    n_out, realised = _close(out, n_out, d, side, base, k, i0, i + 1, price0, raw, slip, hit, qty,
                                             brokerage, rates, gst, realised, best)
                    side = 0
                    rule = after_stop if hit == TRADE_LOSS else after_trail
                    if hit == DAILY_LOSS or rule == NONE:
                        locked = True
                    elif rule == SAME:
                        ready_same, ready_from = was, i + 1 + int(cooldown)
            i += 1
    return n_out


@nb.njit(cache=True, nogil=True)
def _close(out, n, d, side, base, k, i0, i1, price0, raw, slip, reason, qty, brokerage, rates, gst, realised, best):
    price1 = max(raw + slip, 0.05)
    charges = (price0 * rates[d, 0] + price1 * rates[d, 1]) * qty + 2 * gst * brokerage
    net = (price0 - price1) * qty - 2 * brokerage - charges
    if n < out.shape[0]:
        out[n, 0], out[n, 1], out[n, 2], out[n, 3], out[n, 4] = d, side, base[d] + 50 * k, i0, i1
        out[n, 5], out[n, 6], out[n, 7], out[n, 8], out[n, 9] = price0, price1, reason, net, best
    return n + 1, realised + net


@nb.njit(parallel=True, cache=True)
def sweep(index, paise, traded, base, rates, sigs, priors, allows, leaves, which, rules):
    """Many configurations at once. which: the number of the signal, allow and leave arrays each one uses."""
    n, days = rules.shape[0], index.shape[0]
    net = np.zeros((n, days), dtype=np.float32)
    count = np.zeros((n, days), dtype=np.int16)
    wins, stops = np.zeros_like(count), np.zeros_like(count)
    for j in nb.prange(n):
        out = np.zeros((days * 40, 10))
        a, b, c = which[j]
        m = simulate(index, paise, traded, base, rates, sigs[a], priors[a], allows[b], leaves[c], rules[j], out)
        for q in range(min(m, out.shape[0])):
            d = int(out[q, 0])
            net[j, d] += out[q, 8]
            count[j, d] += 1
            wins[j, d] += out[q, 8] > 0
            stops[j, d] += out[q, 7] == TRADE_LOSS
    return net, count, wins, stops


def everything(mk: Market) -> np.ndarray:
    return np.ones((len(mk.dates), 376, 2), dtype=np.bool_)


def nothing(mk: Market) -> np.ndarray:
    return np.zeros((len(mk.dates), 376), dtype=np.int8)


def trades(mk: Market, signal, rules: Rules = Rules(), allow=None, leave=None) -> pd.DataFrame:
    out = np.zeros((len(mk.dates) * 80, 10))
    n = simulate(mk.index, mk.paise, mk.traded, mk.base, mk.rates, *signal, everything(mk) if allow is None else allow,
                 nothing(mk) if leave is None else leave, rules.vector(), out)
    assert n <= len(out)
    t = pd.DataFrame(out[:n], columns=["day", "side", "strike", "entry_minute", "exit_minute", "entry_price",
                                      "exit_price", "reason", "net", "best"])
    t["date"] = mk.dates[t.day.astype(int)]
    t["reason"] = [REASONS[int(x)] for x in t.reason]
    return t.astype({"side": int, "strike": int, "entry_minute": int, "exit_minute": int})


FINAL_TRAIL = {"activation": 30.0, "lock": 10.0, "distance": 20.0}  # config/final.yaml


def check() -> None:
    """Compare with the engine on settings that both support. research/final.py covers the final rules' filters."""
    import yaml

    from nifty_sma.engine import Engine, to_frame
    mk = load_market()
    base = config.load()
    refined = config.override(base, yaml.safe_load((config.ROOT / "config/refined.yaml").read_text()))
    minutes = mk.minutes
    cases = [
        (30, 22, {}, Rules()),
        (30, 22, {"execution": {"slippage_points": 1.0, "intrabar_path": "favourable_first"}}, Rules(slip=1.0, adverse_first=0)),
        (5, 22, {"strategy": {"candle_minutes": 5}}, Rules()),
        (15, 34, {"strategy": {"candle_minutes": 15, "sma_period": 34, "after_trade_stop": "none"}}, Rules(after_stop=NONE)),
        (60, 18, {"strategy": {"candle_minutes": 60, "sma_period": 18}, "risk": {"trailing": {"enabled": False}, "trade_loss": {"pct": 0.03}}},
         Rules(activation=0, stop=0.03 * 3_200_000 / 1300)),
        (30, 22, {"strategy": {"entry_time": "10:45"}, "risk": {"daily_loss": {"pct": 0.015}}}, Rules(entry=90, daily_loss=48_000)),
        (5, 132, {"strategy": {"candle_minutes": 5, "sma_period": 132}, "risk": {"trailing": FINAL_TRAIL}}, Rules(**FINAL_TRAIL)),
    ]
    for candle, period, change, rules in cases:
        cfg = config.override(refined, change)
        s = data.between(data.build_sessions(minutes, candle, period, rules.entry), str(mk.dates[0].date()), str(mk.dates[-1].date()))
        data.attach_options(s, config.ROOT / base["data"]["options"])
        a = to_frame(Engine(cfg).run([x for x in s if x.options]))
        b = trades(mk, sma_signal(mk, candle, period), rules)
        same = len(a) == len(b)
        gap = np.abs(a.net.to_numpy() - b.net.to_numpy()).max() if same else np.nan
        if same:
            same = (a.entry_minute.to_numpy() == b.entry_minute).all() and (a.exit_reason.to_numpy() == b.reason).all()
        print(candle, period, "engine", len(a), round(a.net.sum()), "fast", len(b), round(b.net.sum()), "largest gap", gap, "ok" if same and gap < 0.01 else "DIFFERENT")


if __name__ == "__main__":
    check()
