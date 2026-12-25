"""Can the trades that hit the 1% stop be avoided? Entry filters and premium-based stops on the refined version.

Everything a filter uses is known when the trade opens. With re-entry on the next flip, skipping a trade does not change
any other trade, so a filter is a mask on the trade log. Each choice is made on TUNE (three years) and then scored on
CHECK (two years).
"""
import itertools
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

os.environ.setdefault("OMP_NUM_THREADS", "2")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nifty_sma import config, data  # noqa: E402
from nifty_sma.engine import Engine, to_frame  # noqa: E402
from rl_agent import days_to_expiry  # noqa: E402

START, SPLIT, END = "2021-11-17", pd.Timestamp("2024-11-14"), "2026-11-13"
LAKH = 1e5
FEATURES = {
    "distance": "distance from the SMA, % of price",
    "slope": "SMA slope over 3 candles, in the trade's direction",
    "adx": "ADX(14) on 30-minute candles",
    "crosses": "SMA crosses in the last 22 candles",
    "day_move": "move since today's open, in the trade's direction",
    "overnight": "move since yesterday's close, in the trade's direction",
    "gap": "size of the opening gap",
    "range_position": "place in today's range (1 = extreme in the trade's direction)",
    "range_used": "today's range so far, against the ATM straddle",
    "body": "last candle's body, in the trade's direction",
    "straddle": "ATM straddle, % of price (implied volatility and time left)",
    "premium": "premium received",
    "expiry": "trading days to expiry",
    "stops_today": "stop-outs already taken today",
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


def candle_features(minutes: pd.DataFrame) -> pd.DataFrame:
    c = data.candles(data.regular_days(minutes), 30)
    sma = c.close.rolling(22).mean()
    side = np.sign(c.close - sma)
    day = c.groupby("day")
    first = day.open.transform("first")
    before = c.day.map(day.close.last().shift())
    hi, lo = day.high.cummax(), day.low.cummin()
    return pd.DataFrame({
        "date": c.day, "entry_minute": c.end, "spot": c.close, "signed_distance": (c.close / sma - 1) * 100,
        "signed_slope": (sma / sma.shift(3) - 1) * 100, "adx": adx(c), "crosses": (side != side.shift()).rolling(22).sum(),
        "signed_day_move": (c.close / first - 1) * 100, "signed_overnight": (c.close / before - 1) * 100,
        "gap": (first / before - 1).abs() * 100, "up_position": (c.close - lo) / (hi - lo), "day_range": hi - lo,
        "signed_body": (c.close / c.open - 1) * 100})


def describe(trades: pd.DataFrame, sessions: list, candles: pd.DataFrame) -> pd.DataFrame:
    t = trades.merge(candles, on=["date", "entry_minute"], how="left", validate="one_to_one")
    for f in ("distance", "slope", "day_move", "overnight", "body"):
        t[f] = t[f"signed_{f}"] * t.side
    t["range_position"] = np.where(t.side > 0, t.up_position, 1 - t.up_position)
    books, straddle = {s.date: s for s in sessions}, []
    for r in t.itertuples():
        legs = [books[r.date].candles(k, r.strike) for k in (data.PUT, data.CALL)]
        straddle.append(sum(x[3][r.entry_minute - 1] if x else np.nan for x in legs))
    t["straddle"] = np.array(straddle) / t.spot * 100
    t["range_used"] = t.day_range / np.array(straddle)
    t["premium"] = t.entry_price
    days = [s.date for s in sessions]
    t["expiry"] = t.date.map(dict(zip(days, days_to_expiry(days))))
    stopped = (t.exit_reason == "trade_loss").astype(int)
    t["stops_today"] = stopped.groupby(t.date).cumsum() - stopped
    return t


def score(t: pd.DataFrame, days: pd.DatetimeIndex) -> dict:
    d = t.groupby("date").net.sum().reindex(days, fill_value=0) / LAKH
    eq = d.cumsum()
    return {"net": d.sum(), "fall": (eq.cummax().clip(lower=0) - eq).max(), "win": 100 * (t.net > 0).mean(),
            "trades": len(t), "stops": (t.exit_reason == "trade_loss").sum(), "per_trade": t.net.mean()}


def passed(t: pd.DataFrame) -> pd.Series:
    """How many of the four entry checks a trade passes. The candidate rule takes trades that pass at least 3.

    Each limit skips the weakest 20% of trades on TUNE. The checks are the ones that raised profit there."""
    return ((t.range_used >= 0.42).astype(int) + (t.day_move >= -0.163) + (t.adx <= 33.8) + (t.distance >= 0.0497))


class PremiumStops(Engine):
    """Trade stop as a share of the premium received. `trail` optionally scales the trailing stop the same way."""

    def __init__(self, cfg, share, trail=None):
        super().__init__(cfg)
        self.share, self.trail_shares = share, trail

    def _enter(self, *args):
        t = super()._enter(*args)
        if t:
            if self.share:
                self.trade_rule.level = -self.share * t.entry_price
            if self.trail_shares:
                self.trail.activation, self.trail.lock, self.trail.distance = (x * t.entry_price for x in self.trail_shares)
        return t


def load():
    base = config.load()
    refined = config.override(base, yaml.safe_load((config.ROOT / "config/refined.yaml").read_text()))
    minutes = data.load_minutes(config.ROOT / base["data"]["root"])
    minutes = minutes[(minutes.ts >= "2021-09-01") & (minutes.ts < "2026-11-14")].reset_index(drop=True)
    sessions = data.between(data.build_sessions(minutes, 30, 22, 60), START, END)
    data.attach_options(sessions, config.ROOT / base["data"]["options"])
    return refined, [s for s in sessions if s.options], candle_features(minutes)


def main() -> None:
    cfg, sessions, candles = load()
    days = pd.DatetimeIndex([s.date for s in sessions])
    periods = {"tune": days[days < SPLIT], "check": days[days >= SPLIT]}
    t = describe(to_frame(Engine(cfg).run(sessions)), sessions, candles)
    out = config.ROOT / "results/research"

    def both(name, trades):
        row = {"variant": name}
        for p, ds in periods.items():
            row |= {f"{p}_{k}": v for k, v in score(trades[trades.date.isin(ds)], ds).items()}
        return row

    rows = [both("no filter", t)]
    tune = t[t.date < SPLIT]
    print(pd.concat({"stopped": t[t.exit_reason == "trade_loss"][list(FEATURES)].median(),
                     "others": t[t.exit_reason != "trade_loss"][list(FEATURES)].median()}, axis=1).round(3).to_string())
    for f in FEATURES:
        for skip in (0.2, 1 / 3, 0.5):
            for tail in ("low", "high"):
                cut = tune[f].quantile(skip if tail == "low" else 1 - skip)
                keep = t[t[f] >= cut] if tail == "low" else t[t[f] <= cut]
                if len(keep) < len(t):
                    rows.append(both(f"{f} {'>=' if tail == 'low' else '<='} {cut:.3g}", keep) | {"feature": f})
    table = pd.DataFrame(rows).drop_duplicates("variant")
    table.round(2).to_csv(out / "filters.csv", index=False)
    pick = table[1:].sort_values("tune_net", ascending=False)
    print(table[:1].round(1).to_string(), pick.head(15).round(1).to_string(), sep="\n")
    a = table[1:]
    print("filters:", len(a), "better on tune", (a.tune_net > table.tune_net[0]).sum(), "better on both",
          ((a.tune_net > table.tune_net[0]) & (a.check_net > table.check_net[0])).sum(),
          "rank corr of profit per trade", round(a.tune_per_trade.corr(a.check_per_trade, method="spearman"), 2))

    rows = []
    for share in (None, 0.2, 0.25, 0.3, 0.4, 0.5, 0.75):
        for trail in (None, (0.4, 0.28, 0.12), (0.5, 0.35, 0.15)):
            x = to_frame(PremiumStops(cfg, share, trail).run(sessions))
            rows.append(both(f"stop {share or '1% of capital'}, trail {trail or '40/28/12 points'}", x))
    stops = pd.DataFrame(rows)
    stops.round(2).to_csv(out / "premium_stops.csv", index=False)
    print(stops.round(1).to_string())


def candidate() -> None:
    """The 3-of-4 rule: main result, slippage, and how much depends on the exact limits."""
    cfg, sessions, candles = load()
    days = pd.DatetimeIndex([s.date for s in sessions])
    periods = {"tune": days[days < SPLIT], "check": days[days >= SPLIT], "four_years": days[days >= "2022-11-14"]}
    rows = []
    for slip in (0.5, 1.0):
        x = config.override(cfg, {"execution": {"slippage_points": slip}})
        t = describe(to_frame(Engine(x).run(sessions)), sessions, candles)
        for name, keep in (("all trades", t), ("3 of 4 checks", t[passed(t) >= 3]), ("skipped trades", t[passed(t) < 3])):
            for p, ds in periods.items():
                k = keep[keep.date.isin(ds)]
                rows.append({"slippage": slip, "trades_kept": name, "period": p} | score(k, ds)
                            | {"stop_loss_lakh": k[k.exit_reason == "trade_loss"].net.sum() / LAKH})
        if slip == 0.5:
            c = t[t.date >= SPLIT]
            nets = []
            for r, d, a, g in itertools.product((0.35, 0.42, 0.5), (-0.25, -0.163, -0.05), (30, 33.8, 38), (0.03, 0.05, 0.08)):
                n = (c.range_used >= r).astype(int) + (c.day_move >= d) + (c.adx <= a) + (c.distance >= g)
                nets.append(c.net[n >= 3].sum() / LAKH)
            print("81 nearby limits on CHECK: lowest, median, highest", np.round([min(nets), np.median(nets), max(nets)], 1),
                  "share better than no filter", round(np.mean(np.array(nets) > c.net.sum() / LAKH), 2))
    table = pd.DataFrame(rows).round(2)
    table.to_csv(config.ROOT / "results/research/entry_checks.csv", index=False)
    print(table.to_string())


if __name__ == "__main__":
    main()
    candidate()
