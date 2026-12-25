"""Shared pieces for the wide tests: the entry checks at any minute, periods, scores and batches of runs."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fast  # noqa: E402
from nifty_sma import data  # noqa: E402
from nifty_sma.checks import LIMITS, adx  # noqa: E402

SPLIT = pd.Timestamp("2024-11-14")


def periods(days: pd.DatetimeIndex) -> dict:
    return {"tune": days < SPLIT, "check": days >= SPLIT, "4yr": days >= "2022-11-14", "yr0": days < "2022-11-14"}


def straddle(mk: fast.Market) -> np.ndarray:
    """ATM call plus put at the close of the minute before m, for every day and minute m."""
    n = len(mk.dates)
    out = np.full((n, 376), np.nan)
    close = mk.index[:, :, 3]
    k = ((np.round(close / 50) * 50 - mk.base[:, None]) / 50).round().astype(int)
    ok = (k >= 0) & (k < mk.paise.shape[2])
    d, m = np.nonzero(ok)
    legs = [mk.paise[d, leg, k[d, m], m, 3] for leg in (0, 1)]
    good = (legs[0] >= 0) & (legs[1] >= 0)
    out[d[good], m[good] + 1] = (legs[0] + legs[1])[good] / 100
    return out


def features(mk: fast.Market, candle: int, period: int) -> dict:
    """The four entry checks' inputs at every minute, using only earlier prices. day_move is for a bullish trade."""
    o, h, lo, c = (mk.index[:, :, j] for j in range(4))
    n = len(mk.dates)
    pad = np.full((n, 1), np.nan)

    def shift(x):
        return np.hstack([pad, x])
    f = {"range_used": shift(np.maximum.accumulate(h, 1) - np.minimum.accumulate(lo, 1)) / straddle(mk),
         "day_move": shift((c / o[:, :1] - 1) * 100)}
    c30 = data.candles(data.regular_days(mk.minutes), 30)
    f["adx"] = carry(mk, c30.day, c30.end, adx(c30))
    k = data.candles(data.regular_days(mk.minutes), candle)
    f["distance"] = carry(mk, k.day, k.end, (k.close / k.close.rolling(period).mean() - 1).abs() * 100)
    return f


def carry(mk, day, end, value) -> np.ndarray:
    """A candle's value from the minute it completes until the next candle completes."""
    x = fast.place(mk, day, end, np.nan_to_num(np.asarray(value), nan=-1), np.float64)
    seen = fast.place(mk, day, end, np.ones(len(value)), np.int64)
    at = np.maximum.accumulate(np.where(seen > 0, np.arange(376), 0), 1)
    return np.take_along_axis(x, at, 1)


def passes(f: dict, limits: dict = LIMITS) -> np.ndarray:
    """How many checks pass: day x minute x [bullish, bearish]."""
    same = ((f["range_used"] >= limits["range_used"]).astype(int) + (f["adx"] <= limits["adx_max"])
            + (f["distance"] >= limits["sma_distance"]))
    return np.stack([same + (side * f["day_move"] >= -limits["against_day"]) for side in (1, -1)], -1)


def score(net: np.ndarray, count: np.ndarray, wins: np.ndarray, days: pd.DatetimeIndex, stops=None) -> pd.DataFrame:
    """One row per configuration. Money in lakh."""
    out = {}
    for p, m in periods(days).items():
        if not m.any():
            continue
        x = net[:, m].astype(float) / fast.LAKH
        eq = np.cumsum(x, 1)
        out[f"{p}_net"] = eq[:, -1]
        out[f"{p}_fall"] = (np.maximum(np.maximum.accumulate(eq, 1), 0) - eq).max(1)
        out[f"{p}_win"] = 100 * wins[:, m].sum(1) / np.maximum(count[:, m].sum(1), 1)
        out[f"{p}_n"] = count[:, m].sum(1)
        out[f"{p}_t"] = x.mean(1) / x.std(1) * np.sqrt(m.sum())
    return pd.DataFrame(out)


def run(mk, items: list) -> tuple:
    """items: (label dict, (signal, prior), allow or None, leave or None, Rules). Arrays used more than once are sent
    once, so pass the same object. Returns a table of scores, then net, trades, wins and stop-outs by day."""
    sigs, allows, leaves, which, rules, seen = [], [], [], [], [], {}

    def number(store, value, key):
        if (key, id(value)) not in seen:
            seen[key, id(value)] = len(store)
            store.append(value)
        return seen[key, id(value)]
    every, none = fast.everything(mk), fast.nothing(mk)
    for _, sig, allow, leave, r in items:
        which.append([number(sigs, sig, "s"), number(allows, every if allow is None else allow, "a"),
                      number(leaves, none if leave is None else leave, "l")])
        rules.append(r.vector())
    net, count, wins, stops = fast.sweep(mk.index, mk.paise, mk.traded, mk.base, mk.rates, np.array([s[0] for s in sigs]),
                                         np.array([s[1] for s in sigs]), np.array(allows), np.array(leaves),
                                         np.array(which), np.array(rules))
    table = pd.concat([pd.DataFrame([i[0] for i in items]), score(net, count, wins, mk.dates)], axis=1)
    return table, net, count, wins, stops
