"""Test the entry checks on May 2017 to Nov 2021, which nothing here was tuned on.

There are no option prices for those years, so they are modelled with Black-Scholes from the real index and its recent
volatility. The model is too smooth: on 2021-2026 it gives far more profit than real prices do. Use it only to compare
the trades the checks keep with those they skip, never for the size of the profit.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.special import ndtr

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import filters  # noqa: E402
from nifty_sma import config, data  # noqa: E402
from nifty_sma.data import OptionBook  # noqa: E402
from nifty_sma.engine import Engine, to_frame  # noqa: E402

FIRST_REAL = pd.Timestamp("2021-11-17")


def years_left(days, minute):
    return (days + (375 - minute) / 375) / 252


def recent_volatility(minutes: pd.DataFrame) -> pd.DataFrame:
    """Close-to-close and high-low volatility of the previous 10 days, a year."""
    m = data.regular_days(minutes)
    d = m.groupby(m.ts.dt.normalize()).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
    a = (np.log(d.close / d.close.shift()) ** 2).rolling(10).mean()
    b = (np.log(d.high / d.low) ** 2 / (4 * np.log(2))).rolling(10).mean()
    return (pd.DataFrame({"close": a, "range": b}) ** 0.5 * 252**0.5).shift().dropna()


def fit(sessions, expiry, vol):
    """Implied volatility at 10:15 as a line in recent volatility, from the days with real prices."""
    x, y = [], []
    for s, d in zip(sessions, expiry):
        if s.options:
            spot = s.close[59]
            legs = [s.candles(k, round(spot / 50) * 50) for k in (data.PUT, data.CALL)]
            straddle = sum(q[3][59] if q else np.nan for q in legs)
            if np.isfinite(straddle):
                x.append([1, *vol.loc[s.date]])
                y.append(straddle / spot / 0.798 / years_left(d, 60) ** 0.5)
    return np.linalg.lstsq(np.array(x), np.array(y), rcond=None)[0]


def model_book(s, days, iv) -> OptionBook:
    strikes = np.arange(np.floor(np.nanmin(s.low) / 50) * 50 - 50, np.nanmax(s.high) + 101, 50)
    k = strikes[:, None]
    sd = iv * np.maximum(years_left(days, np.arange(375)), 1e-6) ** 0.5

    def price(index, call):
        index = np.array(index)
        d1 = np.log(index / k) / sd + sd / 2
        value = index * ndtr(d1) - k * ndtr(d1 - sd)
        return np.maximum(value if call else value - index + k, 0.05)
    calls = np.stack([price(x, True) for x in (s.open, s.high, s.low, s.close)], -1)
    puts = np.stack([price(x, False) for x in (s.open, s.low, s.high, s.close)], -1)
    return OptionBook(strikes, np.stack([calls, puts]))


def main() -> None:
    base = config.load()
    cfg = config.override(base, yaml.safe_load((config.ROOT / "config/refined.yaml").read_text()))
    minutes = data.load_minutes(config.ROOT / base["data"]["root"])
    minutes = minutes[minutes.ts < "2026-11-14"].reset_index(drop=True)
    vol = recent_volatility(minutes)
    sessions = data.between(data.build_sessions(minutes, 30, 22, 60), "2017-05-15", "2026-11-13")
    sessions = [s for s in sessions if s.date in vol.index]
    expiry = filters.days_to_expiry([s.date for s in sessions])
    data.attach_options([s for s in sessions if s.date >= FIRST_REAL], config.ROOT / base["data"]["options"])
    w = fit(sessions, expiry, vol)
    for s, d in zip(sessions, expiry):
        s.options = model_book(s, d, max(float(w @ [1, *vol.loc[s.date]]), 0.07))
    t = filters.describe(to_frame(Engine(cfg).run(sessions)), sessions, filters.candle_features(minutes))
    days = pd.DatetimeIndex([s.date for s in sessions])
    ok, rows = filters.passed(t) >= 3, []
    for period, ds in (("2017-2021", days[days < FIRST_REAL]), ("2021-2026", days[days >= FIRST_REAL])):
        for name, mask in (("all trades", ok | ~ok), ("3 of 4 checks", ok), ("skipped trades", ~ok)):
            rows.append({"modelled_period": period, "trades_kept": name} | filters.score(t[mask & t.date.isin(ds)], ds))
    table = pd.DataFrame(rows).round(2)
    table.to_csv(config.ROOT / "results/research/entry_checks_older_data.csv", index=False)
    print(table.to_string())


if __name__ == "__main__":
    main()
