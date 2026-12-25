"""The final review: what each setting does in two separate periods, and how much of the best result is luck.

    python research/wide_tests.py candles   # candle and SMA length, for example 5-minute candles
    python research/wide_tests.py changes   # one change at a time, averaged over 54 nearby versions of the final rules
    python research/wide_tests.py random    # 12,000 random rule sets, about 3 minutes

"real" is 14 Nov 2022 to 13 Nov 2026 with real option prices. "older" is May 2017 to Nov 2021 with estimated prices in
today's points, and "older_raw" the same at the prices of the time (see older_data.py). Money in Rs lakh.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fast  # noqa: E402
import lab  # noqa: E402
import older_data  # noqa: E402
from fast import FINAL_TRAIL, FLIP, NONE, SAME, Rules  # noqa: E402
from nifty_sma import config, data  # noqa: E402

OUT = config.ROOT / "results/research"
BAND, NEED = 0.05, 3
SIGNALS = ((5, 132), (10, 66), (15, 44), (30, 22), (30, 26), (60, 11))  # all look back about 11 hours
STARTS = range(50, 91, 5)  # 10:05 to 10:45
FOUR_YEARS = "2022-11-14"


def markets() -> dict:
    real, vix = fast.load_market(), older_data.load_vix()
    minutes, model = data.load_minutes(config.ROOT / config.load()["data"]["root"]), older_data.Model.fit(real, vix)
    return {"real": real, "older": older_data.market(model, vix, minutes, level=older_data.TODAY),
            "older_raw": older_data.market(model, vix, minutes)}


class Book:
    """One market with its signals and entry checks, each worked out once."""

    def __init__(self, mk: fast.Market):
        self.mk, self.signals, self.counts, self.allowed = mk, {}, {}, {}

    def signal(self, candle, period, band=BAND):
        key = (candle, period, band)
        if key not in self.signals:
            self.signals[key] = fast.sma_signal(self.mk, *key)
        return self.signals[key]

    def allow(self, candle, period, need=NEED):
        if not need:
            return None
        key = (candle, period)
        if key not in self.counts:
            self.counts[key] = lab.passes(lab.features(self.mk, *key))
        if (key, need) not in self.allowed:
            self.allowed[key, need] = self.counts[key] >= need
        return self.allowed[key, need]

    def helper(self, candle, period) -> np.ndarray:
        """The side of a second SMA at every minute, from the last completed candle."""
        key = ("helper", candle, period)
        if key not in self.signals:
            sig, prior = self.signal(candle, period, 0.0)
            at = np.maximum.accumulate(np.where(sig != 0, np.arange(376), 0), 1)
            side = np.take_along_axis(sig, at, 1)
            self.signals[key] = np.where(side == 0, prior[:, None], side).astype(np.int8)
        return self.signals[key]

    def run(self, items: list, days_from=None) -> tuple[pd.DataFrame, np.ndarray]:
        """Scores over all days, or from a date. Returns the table and the daily net."""
        table, net, count, wins, _ = lab.run(self.mk, items)
        m = self.mk.dates >= (days_from or self.mk.dates[0])
        x = net[:, m].astype(float) / fast.LAKH
        eq, n = np.cumsum(x, 1), count[:, m].sum(1)
        labels = pd.DataFrame([i[0] for i in items])
        return labels.assign(net=eq[:, -1], fall=(np.maximum(np.maximum.accumulate(eq, 1), 0) - eq).max(1),
                             win=100 * wins[:, m].sum(1) / np.maximum(n, 1), trades=n), net / fast.LAKH


def first_day(name):
    return FOUR_YEARS if name == "real" else None


def candles() -> None:
    """The final rules on other candles and SMA lengths. First entry 10:15."""
    sizes = [(3, 22), (5, 22), (5, 44), (5, 66), (5, 132), (10, 22), (10, 66), (15, 22), (15, 44), (30, 11), (30, 18),
             (30, 22), (30, 26), (30, 33), (30, 44), (60, 11), (60, 22)]
    out = {}
    for name, mk in markets().items():
        b = Book(mk)
        items = [({"candle": c, "sma": p, "slippage": s}, b.signal(c, p), b.allow(c, p), None, Rules(slip=s, **FINAL_TRAIL))
                 for c, p in sizes for s in (0.5, 1.0)]
        out[name] = b.run(items, first_day(name))[0].set_index(["candle", "sma", "slippage"])
    save(pd.concat(out, axis=1), "wide_candles.csv")


def changes() -> None:
    """name -> (band, checks needed, helper, changed rules)"""
    trail = {f"trail +{a}/{lk}/{d}": dict(activation=a, lock=lk, distance=d)
             for a, lk, d in ((20, 10, 10), (40, 28, 12), (25, 5, 20), (30, 5, 25), (30, 0, 30), (40, 15, 25), (40, 20, 20), (50, 20, 30))}
    points = Rules().stop  # 1% of Rs 32 lakh on 1,300 units
    rules = trail | {
        "no trailing stop": dict(activation=0),
        "trade stop 0.75%": dict(stop=0.75 * points), "trade stop 1.25%": dict(stop=1.25 * points),
        "trade stop 2%": dict(stop=2 * points), "no trade stop": dict(stop=1e6),
        "one strike out of the money": dict(offset=-1), "one strike in the money": dict(offset=1),
        "profit target 20 points": dict(target=20), "profit target 40 points": dict(target=40),
        "move stop to breakeven at +20": dict(early_at=20, early_lock=0),
        "leave after 60 minutes without profit": dict(time_stop=60, time_points=0),
        "no trade after a stop": dict(after_stop=NONE), "same side again 30 minutes after a stop": dict(after_stop=SAME, cooldown=30),
        "same side again 30 minutes after the trail": dict(after_trail=SAME, cooldown=30),
        "at most 2 trades a day": dict(max_trades=2), "last entry 13:15": dict(last_entry=240),
        "square off 14:30": dict(end=315), "stop for the day at +40,000": dict(daily_profit=40_000),
        "limit order 0.5 better for 5 minutes, then market": dict(limit=0.5, limit_minutes=5),
        "limit order 0.5 better for 5 minutes, else skip": dict(limit=0.5, limit_minutes=5, limit_then_market=0)}
    versions = {"final rules": (BAND, NEED, None, {}), "no band": (0.0, NEED, None, {}), "band 0.025%": (0.025, NEED, None, {}),
                "band 0.1%": (0.1, NEED, None, {}), "no entry checks": (BAND, 0, None, {}), "all 4 entry checks": (BAND, 4, None, {}),
                "refined version (no band, no checks, 40/28/12)": (0.0, 0, None, dict(activation=40, lock=28, distance=12)),
                "enter only if the 5-minute 22 SMA agrees": (BAND, NEED, "enter", {}),
                "leave when the 5-minute 22 SMA turns": (BAND, NEED, "leave", {})}
    versions |= {k: (BAND, NEED, None, v) for k, v in rules.items()}
    out, extra = {}, {}
    for name, mk in markets().items():
        b, items = Book(mk), []
        side = b.helper(5, 22)
        agree, leave = np.stack([side == 1, side == -1], -1), b.signal(5, 22, 0.0)[0]
        ok = {g: b.allow(*g) & agree for g in SIGNALS}
        for v, (band, need, helper, change) in versions.items():
            for g in SIGNALS:
                for e in STARTS:
                    for s in (0.5, 1.0):
                        items.append(({"version": v, "slippage": s}, b.signal(*g, band), ok[g] if helper == "enter" else b.allow(*g, need),
                                      leave if helper == "leave" else None, Rules(**FINAL_TRAIL | dict(entry=e, slip=s) | change)))
        r, net = b.run(items, first_day(name))
        t = r.groupby(["version", "slippage"], sort=False).mean().unstack()
        out[name] = pd.DataFrame({"net": t.net[0.5], "fall": t.fall[0.5], "win": t.win[0.5], "trades": t.trades[0.5], "net_slippage_1": t.net[1.0]})
        daily = pd.DataFrame(net).groupby([r.version, r.slippage], sort=False).mean()
        gain = daily.xs(0.5, level=1) - daily.loc[("final rules", 0.5)]
        extra[name, "t_vs_final"] = gain.mean(axis=1) / gain.std(axis=1) * gain.shape[1] ** 0.5
    table = pd.concat(out, axis=1)
    for k, v in extra.items():
        table[k] = v
    save(table.sort_index(axis=1, level=0, sort_remaining=False), "wide_changes.csv")


def random(n: int = 12_000) -> None:
    rng = np.random.default_rng(7)
    hours = (5.5, 8, 11, 14, 18)
    sizes = sorted({(c, max(round(h * 60 / c), 2), h) for c in (5, 10, 15, 30, 60) for h in hours}
                   | {(5, 22, 1.8), (10, 22, 3.7)})
    levels = {"size": range(len(sizes)), "band": (0, 0.025, 0.05, 0.075, 0.1, 0.15), "start": range(45, 91, 5),
              "checks": (0, 2, 3, 4), "activation": (0, 15, 20, 25, 30, 35, 40, 50, 60, 100), "distance": (8, 12, 16, 20, 25, 30),
              "stop_pct": (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 1e4), "strikes_in": (-1, 0, 1), "after_stop": (NONE, FLIP, SAME),
              "last_entry": (180, 240, 300, 359), "max_trades": (1, 2, 3, 99)}
    x = pd.DataFrame({k: np.array(list(v))[rng.integers(0, len(v), n)] for k, v in levels.items()})
    x["candle"], x["hours"] = [sizes[i][0] for i in x["size"]], [sizes[i][2] for i in x["size"]]

    def item(b, r, slip):
        c, p, _ = sizes[r.size_]
        return ({"i": r.Index}, b.signal(c, p, r.band), b.allow(c, p, r.checks), None,
                Rules(entry=r.start, activation=r.activation, lock=max(r.activation - r.distance, 0), distance=r.distance,
                      stop=r.stop_pct * Rules().stop, offset=r.strikes_in, after_stop=r.after_stop,
                      cooldown=30 if r.after_stop == SAME else 0, last_entry=r.last_entry, max_trades=r.max_trades, slip=slip))
    rows, net, win = list(x.rename(columns={"size": "size_"}).itertuples()), {}, {}
    books = {k: Book(m) for k, m in markets().items()}
    for name, slip in (("real", 0.5), ("real", 1.0), ("older", 0.5), ("older_raw", 0.5)):
        parts = [books[name].run([item(books[name], r, slip) for r in rows[i:i + 3000]], first_day(name)) for i in range(0, n, 3000)]
        net[name, slip], win[name, slip] = np.vstack([p[1] for p in parts]).astype(np.float32), np.concatenate([p[0].win for p in parts])
        print(name, slip, "done", flush=True)
    days = books["real"].mk.dates
    late, tune = days >= FOUR_YEARS, days < lab.SPLIT
    x["real"], x["real_slippage_1"] = net["real", 0.5][:, late].sum(1), net["real", 1.0][:, late].sum(1)
    x["older"], x["older_raw"] = net["older", 0.5].sum(1), net["older_raw", 0.5].sum(1)
    x["win_real"], x["win_older"] = win["real", 0.5], win["older", 0.5]
    effects = {}
    for c in ("candle", "hours", "band", "checks", "activation", "distance", "stop_pct", "strikes_in", "after_stop", "last_entry", "max_trades", "start"):
        use = x if c in ("candle", "hours") else x[(x.hours >= 8) & ((x.activation > 0) | (c != "distance"))]
        effects[c] = use.groupby(c)[["real", "real_slippage_1", "older", "older_raw", "win_real", "win_older"]].mean()
    save(pd.concat(effects, names=["setting", "value"]), "wide_random_effects.csv")

    luck = {"rule_sets": n}
    for slip in (0.5, 1.0):
        d = net["real", slip]
        a, b = d[:, tune].sum(1), d[:, ~tune].sum(1)
        best = np.argsort(-a)
        luck[f"slippage {slip}"] = {
            "share_profitable_4_years": float((d[:, late].sum(1) > 0).mean()),
            "first_3_years_then_last_2": {f"best {k}": [float(a[best[:k]].mean()), float(b[best[:k]].mean())] for k in (1, 10, 100, n)},
            "rechosen_every_quarter_4_years": {f"best {k}": quarterly(d, days, k) for k in (1, 20, 200)},
            "chance_that_no_rule_set_has_an_edge": reality_check(d)}
    both = {}
    for name in ("older", "older_raw"):
        y, order = x[name].to_numpy(), np.argsort(-net["real", 0.5].sum(1))
        both[name] = {"rank_correlation_with_real": float(pd.Series(net["real", 0.5].sum(1)).corr(x[name], method="spearman"))} | {
            f"average made by the best {k} on real prices": float(y[order[:k]].mean()) for k in (10, 100, n)}
    luck["same_rule_sets_in_2017_2021"] = both
    (OUT / "wide_luck.json").write_text(json.dumps(luck, indent=1))
    print(json.dumps(luck, indent=1))


def quarterly(d: np.ndarray, days: pd.DatetimeIndex, k: int) -> float:
    """Each quarter, trade the k rule sets with the most profit so far."""
    total, seen = 0.0, np.cumsum(d, 1)
    starts = [days.searchsorted(pd.Timestamp(FOUR_YEARS) + pd.DateOffset(months=3 * i)) for i in range(17)]
    for i, j in zip(starts[:-1], starts[1:]):
        if j > i:
            total += (seen[:, j - 1] - seen[:, i - 1])[np.argsort(-seen[:, i - 1])[:k]].mean()
    return float(total)


def reality_check(d: np.ndarray, draws: int = 400, block: int = 10) -> float:
    """White's reality check on t-values: how often would the best of these rule sets look this good with no edge at all?"""
    rng, n = np.random.default_rng(1), d.shape[1]
    d = d[d.std(1) > 1e-6]
    scaled = ((d - d.mean(1, keepdims=True)) / d.std(1, keepdims=True)).astype(np.float32)
    weights = np.zeros((n, draws), np.float32)
    for q in range(draws):  # resample days in blocks of random length
        new = rng.random(n) < 1 / block
        new[0] = True
        group = np.cumsum(new) - 1
        begin = np.flatnonzero(new)
        weights[:, q] = np.bincount((rng.integers(0, n, len(begin))[group] + np.arange(n) - begin[group]) % n, minlength=n)
    by_luck = (scaled @ weights).max(0) / n**0.5
    return float((by_luck >= (d.mean(1) / d.std(1)).max() * n**0.5).mean())


def save(table: pd.DataFrame, name: str) -> None:
    table.round(2).to_csv(OUT / name)
    with pd.option_context("display.width", 240, "display.max_columns", 60, "display.max_rows", 500):
        print(table.round(1).to_string())


if __name__ == "__main__":
    {"candles": candles, "changes": changes, "random": random}[sys.argv[1]]()
