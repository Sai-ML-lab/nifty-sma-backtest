"""Test the rules on May 2017 to Nov 2021, years that no rule was chosen on.

Real 1-minute option prices for those years are not in this project, so they are estimated with Black-Scholes from the
real index and India VIX. The estimate is fitted to the real prices of Nov 2021 to Apr 2023, where both exist, and
checked there. It can still be off by about 1 point a trade, which is Rs 19 lakh over 1,450 trades of 1,300 units: read
the results for direction, not for the exact amount.
"""
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fast  # noqa: E402
import lab  # noqa: E402
from fast import Rules  # noqa: E402
from nifty_sma import config, data  # noqa: E402
from nifty_sma.data import OptionBook  # noqa: E402
from rl_agent import days_to_expiry  # noqa: E402

START, END = "2017-05-15", "2021-11-16"
VIX = config.ROOT / "data/raw/india-vix/NSE_INDIAVIX_1D.csv"
LAST = 4  # days to expiry; anything longer is treated as 4
AT = 60  # 10:15
WIDEN = 0.33  # points added to each side of a minute bar, so that the median bar is as wide as a real one
TODAY = 24_000.0  # index level used to express old prices in today's points


def load_vix() -> pd.DataFrame:
    v = pd.read_csv(VIX, usecols=["time", "open", "close"])
    v.index = pd.to_datetime(v.time + 330 * 60, unit="s").dt.normalize()
    return v[~v.index.duplicated()]


def black_scholes(forward, strike, sd, call: bool):
    d = np.log(forward / strike) / sd + sd / 2
    value = forward * ndtr(d) - strike * ndtr(d - sd)
    return value if call else value - forward + strike


def implied_sd(forward, strike, straddle):
    """Total volatility left until expiry, from the price of a call plus a put."""
    lo, hi = np.full(forward.shape, 1e-5), np.full(forward.shape, 0.6)
    for _ in range(40):
        mid = (lo + hi) / 2
        low = black_scholes(forward, strike, mid, True) + black_scholes(forward, strike, mid, False) < straddle
        lo, hi = np.where(low, mid, lo), np.where(low, hi, mid)
    return (lo + hi) / 2


@dataclass
class Model:
    level: np.ndarray  # log volatility left at 10:15: one constant for each number of days to expiry, then the VIX slope
    path: np.ndarray  # [days to expiry, minute]: volatility left, compared with 10:15
    tilt: np.ndarray  # change in log volatility when the index moves by the volatility left
    vix_share: float  # how much of a day's VIX move reaches weekly options
    basis: np.ndarray  # forward price above the index at 10:15, as a share of the index

    @classmethod
    def fit(cls, mk: fast.Market, vix: pd.DataFrame) -> "Model":
        """Follow the 10:15 ATM strike through every real day."""
        n = np.minimum(days_to_expiry(list(mk.dates)), LAST)
        rows, spot = np.arange(len(n)), mk.index[:, AT, 0]
        k = ((np.round(spot / 50) * 50 - mk.base) / 50).astype(int)
        strike = (mk.base + 50 * k)[:, None]
        put, call = (np.where(p > 0, p / 100, np.nan) for p in (mk.paise[rows, leg, k, :, 0] for leg in (0, 1)))
        forward = strike + call - put
        good = np.isfinite(forward)
        sd = np.where(good, implied_sd(np.where(good, forward, strike), strike, np.where(good, call + put, 1.0)), np.nan)
        v = vix.reindex(mk.dates)
        known = v.open.notna().to_numpy() & np.isfinite(sd[:, AT])
        x = np.column_stack([n == q for q in range(LAST + 1)] + [np.log(v.open / 100)])[known]
        level = np.linalg.lstsq(x, np.log(sd[known, AT]), rcond=None)[0]
        change, moved = np.log(sd / sd[:, [AT]]), np.log(mk.index[:, :, 0] / spot[:, None]) / sd[:, [AT]]
        path, tilt, basis = np.ones((LAST + 1, 375)), np.zeros(LAST + 1), np.zeros(LAST + 1)
        for q in range(LAST + 1):
            m = n == q
            mean = np.nanmean(change[m], 0)
            path[q] = np.exp(pd.Series(mean).rolling(5, center=True, min_periods=1).mean())
            a, b = moved[m][:, 90:345:15], (change[m] - mean)[:, 90:345:15]
            use = np.isfinite(b) & (np.abs(a) < 1.5)
            tilt[q] = np.polyfit(a[use], b[use], 1)[0]
            basis[q] = np.nanmedian((forward[m, AT] - spot[m]) / spot[m])
        late = change[:, 360] - np.log(path[n, 360])
        use = known & np.isfinite(late) & (n > 0)
        return cls(level, path, tilt, np.polyfit(np.log(v.close / v.open).to_numpy()[use], late[use], 1)[0], basis)

    def book(self, prices: list, days: int, vix_open: float, vix_close: float) -> OptionBook:
        """Option candles for one day. prices: index open, high, low and close by minute."""
        q, day = min(days, LAST), np.arange(375) / 375
        o, h, lo, c = prices
        start = np.exp(self.level[q] + self.level[-1] * np.log(vix_open / 100))
        vix = (1 + day * (vix_close / vix_open - 1)) ** (self.vix_share if q else 0)
        moved = np.clip(np.log(o / o[AT]) / start, -1.5, 1.5)
        sd = start * self.path[q] * vix * np.exp(self.tilt[q] * moved)
        strikes = np.arange(np.floor(lo.min() / 50) * 50 - 100, h.max() + 151, 50)
        up = 1 + self.basis[q] * (1 - day / (q + 1))

        def price(index, call, shift=0.0):
            return np.maximum(black_scholes(index * up, strikes[:, None], sd, call) + shift, 0.05)
        calls = np.stack([price(o, True), price(h, True, WIDEN), price(lo, True, -WIDEN), price(c, True)], -1)
        puts = np.stack([price(o, False), price(lo, False, WIDEN), price(h, False, -WIDEN), price(c, False)], -1)
        return OptionBook(strikes, np.stack([calls, puts]))


def halted(close: np.ndarray) -> np.ndarray:
    """Minutes with no market: the index frozen for 10 minutes or more before 15:00, as in the March 2020 halts."""
    flat = pd.Series(np.r_[False, np.diff(close) == 0])
    run = flat.groupby((~flat).cumsum()).transform("sum").to_numpy()
    return flat.to_numpy() & (run >= 10) & (np.arange(375) < 345)


def market(model: Model, vix: pd.DataFrame, minutes: pd.DataFrame, start=START, end=END, level: float | None = None) -> fast.Market:
    """Estimated prices for every day with a VIX value. `level` rescales each day so that NIFTY opens there."""
    first = pd.Timestamp(start) - pd.Timedelta(days=120)
    m = minutes[(minutes.ts >= first) & (minutes.ts < pd.Timestamp(end) + pd.Timedelta(days=1))].reset_index(drop=True)
    sessions = [s for s in data.between(data.build_sessions(m, 30, 22, AT), start, end) if s.date in vix.index]
    closed = []
    for s, days in zip(sessions, days_to_expiry([s.date for s in sessions])):
        close = pd.Series(s.close, dtype=float).bfill().to_numpy()
        prices = [np.where(np.isfinite(x), x, close) for x in (np.array(p, float) for p in (s.open, s.high, s.low, s.close))]
        closed.append(halted(close))
        if level:
            prices = [p * level / prices[0][0] for p in prices]
        s.open, s.high, s.low, s.close = (p.tolist() for p in prices)
        s.options = model.book(prices, days, vix.open[s.date], vix.close[s.date])
    mk = fast.pack(sessions, m)
    mk.traded[:] &= ~np.array(closed)[:, None, None, :]
    return mk


def versions(mk: fast.Market) -> dict:
    """The rules at each stage of this research: (signal, entries allowed, Rules)."""
    plain, band = fast.sma_signal(mk, 30, 22), fast.sma_signal(mk, 30, 22, 0.05)
    ok = lab.passes(lab.features(mk, 30, 22)) >= 3
    return {"original, tick stops": (plain, None, Rules(activation=100, lock=90, distance=10, stop=0.02 * 3_200_000 / 1300)),
            "refined": (plain, None, Rules()), "refined + entry checks": (plain, ok, Rules()),
            "band + wider trail": (band, None, Rules(**fast.FINAL_TRAIL)), "final rules": (band, ok, Rules(**fast.FINAL_TRAIL))}


def scores(mk: fast.Market, label: str, slips=(0.5, 1.0)) -> list[dict]:
    rows = []
    for name, (signal, allow, rules) in versions(mk).items():
        for slip in slips:
            t = fast.trades(mk, signal, fast.replace(rules, slip=slip), allow)
            d = t.groupby("date").net.sum().reindex(mk.dates, fill_value=0) / fast.LAKH
            eq = d.cumsum()
            rows.append({"prices": label, "rules": name, "slippage": slip, "net": d.sum(),
                         "worst_fall": (eq.cummax().clip(lower=0) - eq).max(), "worst_day": d.min(),
                         "win_rate": 100 * (t.net > 0).mean(), "trades": len(t), "days": len(d)}
                        | {f"year_from_nov_{y}": d[f"{y}-11-14":f"{y + 1}-11-13"].sum() for y in range(2016, 2022)})
    return rows


def main() -> None:
    minutes, vix, real = data.load_minutes(config.ROOT / config.load()["data"]["root"]), load_vix(), fast.load_market()
    model = Model.fit(real, vix)
    both = real.dates.isin(vix.index)
    same = fast.Market(real.dates[both], real.index[both], real.paise[both], real.traded[both], real.base[both],
                       real.rates[both], real.minutes)
    a, b = str(same.dates[0].date()), str(same.dates[-1].date())
    rows = scores(same, "real, Nov 2021 to Apr 2023") + scores(market(model, vix, minutes, a, b), "estimated, Nov 2021 to Apr 2023")
    rows += scores(market(model, vix, minutes), "estimated, May 2017 to Nov 2021")
    rows += scores(market(model, vix, minutes, level=TODAY), "estimated, May 2017 to Nov 2021, in today's points")
    table = pd.DataFrame(rows).round(2)
    table.to_csv(config.ROOT / "results/research/older_data.csv", index=False)
    print(table.to_string())


if __name__ == "__main__":
    main()
