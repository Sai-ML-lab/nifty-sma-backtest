"""Optional entry checks: a trade opens only if enough of four conditions hold. Off unless a session's `refused` is set."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import CALL, PUT, STRIKE_STEP, Session, candles, regular_days

LIMITS = {
    "range_used": 0.42,  # today's range so far, at least this share of the ATM call plus put
    "against_day": 0.163,  # % NIFTY may have moved against the trade since the open
    "adx_max": 33.8,  # ADX(14) on 30-minute candles
    "sma_distance": 0.0497,  # % between price and the SMA, at least
}


def adx(c: pd.DataFrame, n: int = 14) -> pd.Series:
    up, down = c.high.diff(), -c.low.diff()
    prev = c.close.shift()
    tr = pd.concat([c.high - c.low, (c.high - prev).abs(), (c.low - prev).abs()], axis=1).max(axis=1)

    def smooth(x):
        return x.ewm(alpha=1 / n, adjust=False).mean()
    plus = smooth(up.where((up > down) & (up > 0), 0.0)) / smooth(tr)
    minus = smooth(down.where((down > up) & (down > 0), 0.0)) / smooth(tr)
    return 100 * smooth((plus - minus).abs() / (plus + minus))


def apply(sessions: list[Session], minutes: pd.DataFrame, need: int = 3, limits: dict = LIMITS,
          candle_minutes: int = 30, sma_period: int = 22) -> None:
    """Mark the entries that pass fewer than `need` checks. Uses only prices from before each candle's end."""
    df = regular_days(minutes)
    c, c30 = candles(df, candle_minutes), candles(df, 30)
    c["distance"] = (c.close / c.close.rolling(sma_period).mean() - 1).abs() * 100
    trend = {(d, e): v for d, e, v in zip(c30.day, c30.end, adx(c30))}
    distance = {d: dict(zip(g.end, g.distance)) for d, g in c.groupby("day")}
    for s in sessions:
        refused = set()
        for end, gap in distance[s.date].items():
            spot = s.close[end - 1]
            strike = round(spot / STRIKE_STEP) * STRIKE_STEP
            legs = [s.candles(kind, strike) for kind in (CALL, PUT)]
            straddle = sum(x[3][end - 1] if x else np.nan for x in legs)
            used = (max(s.high[:end]) - min(s.low[:end])) / straddle
            move = (spot / s.open[0] - 1) * 100
            strength = trend.get((s.date, end - end % 30), np.nan)
            same = (used >= limits["range_used"]) + (strength <= limits["adx_max"]) + (gap >= limits["sma_distance"])
            refused |= {(end, side) for side in (1, -1) if same + (side * move >= -limits["against_day"]) < need}
        s.refused = frozenset(refused)
