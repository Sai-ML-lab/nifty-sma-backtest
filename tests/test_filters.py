import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research"))
import filters  # noqa: E402


def minutes(seed=0, days=12):
    rng = np.random.default_rng(seed)
    ts = np.concatenate([pd.date_range(d + pd.Timedelta(minutes=555), periods=375, freq="min")
                         for d in pd.bdate_range("2025-01-06", periods=days)])
    p = 20000 + rng.normal(0, 5, len(ts)).cumsum()
    return pd.DataFrame({"ts": ts, "open": p, "high": p + 3, "low": p - 3, "close": p + 1})


def test_features_do_not_use_later_prices():
    a, b = minutes(), minutes()
    cut = b.ts >= b.ts.iloc[-1].normalize() + pd.Timedelta(minutes=615)  # change everything from 10:15 on the last day
    b.loc[cut, ["open", "high", "low", "close"]] += 500
    x, y = (filters.candle_features(m) for m in (a, b))
    known = (x.date < x.date.max()) | (x.entry_minute <= 60)
    pd.testing.assert_frame_equal(x[known], y[known])
    assert not x[~known].equals(y[~known])


def test_checks_are_counted():
    t = pd.DataFrame({"range_used": [0.5, 0.1], "day_move": [0.0, -1.0], "adx": [20.0, 50.0], "distance": [0.01, 0.01]})
    assert filters.passed(t).tolist() == [3, 0]
