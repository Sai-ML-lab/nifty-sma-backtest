"""Run the final rules once on real option prices from January 2017 to December 2020 (Bhat, Zenodo 10899828).

Nothing is tuned here. The source has monthly expiries only, so the days fall into two groups:
- before 11 Feb 2019 NIFTY had no weekly options, so the monthly option is what the rules would have sold;
- after that the rules would have sold a weekly option, which is the same one only in a monthly expiry's last week.
Prices are used as they were, and also in today's points: each day is rescaled so that NIFTY opens at 24,000.

    python research/monthly_data.py          # main engine, writes real_2017_2020.csv
    python research/monthly_data.py nearby   # compiled engine: candles and 54 nearby versions, real_2017_2020_nearby.csv
"""
import io
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numba as nb
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fast  # noqa: E402
import older_data  # noqa: E402
import wide_tests  # noqa: E402
from nifty_sma import checks, config, data  # noqa: E402
from nifty_sma.engine import Engine, minute_of, to_frame  # noqa: E402

START, END, WEEKLY_FROM = "2017-01-16", "2020-12-31", pd.Timestamp("2019-02-11")
FOLDER = config.ROOT / "data/processed/options_monthly"
SPOT = config.ROOT / "data/raw/bhat-2017-2020/spot_futures.zip"
LAKH = 1e5


def load_minutes() -> pd.DataFrame:
    """The project's index candles, with January to March 2017 from the option source (it labels a minute by its end)."""
    m = data.load_minutes(config.ROOT / config.load()["data"]["root"])
    inner = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(SPOT).read("Nifty spot and futures data/2017.zip")))
    b = pd.read_csv(inner.open("2017/NIFTY.csv"), header=None, usecols=range(1, 7))
    b.columns = ["d", "t", "open", "high", "low", "close"]
    b["ts"] = pd.to_datetime(b.d + " " + b.t, format="%Y/%m/%d %H:%M") - pd.Timedelta(minutes=1)
    b = b[(b.ts < m.ts.min().normalize()) & (b.ts.dt.hour * 60 + b.ts.dt.minute).between(555, 929)]
    cols = ["ts", "open", "high", "low", "close"]
    m = pd.concat([b[cols], m[cols]], ignore_index=True)
    return m[m.ts < pd.Timestamp(END) + pd.Timedelta(days=1)].drop_duplicates("ts", ignore_index=True)


def versions() -> dict:
    base = config.load()
    final = yaml.safe_load((config.ROOT / "config/final.yaml").read_text())
    band, need = final["filters"]["sma_band_pct"], final.pop("filters")["checks_needed"]
    refined = yaml.safe_load((config.ROOT / "config/refined.yaml").read_text())
    tick = {"cadence": "tick"}
    original = {"risk": {"trade_loss": tick, "daily_loss": tick,
                         "trailing": {"activation": 100, "lock": 90, "distance": 10, "update_cadence": "tick", "trigger_cadence": "tick"}}}
    return {k: (config.override(base, c), b, n) for k, (c, b, n) in {
        "original, tick stops": (original, 0.0, 0), "refined": (refined, 0.0, 0), "refined + entry checks": (refined, 0.0, need),
        "band + wider trail": (final, band, 0), "final rules": (final, band, need)}.items()}


def sessions_for(cfg: dict, band: float, need: int) -> list:
    minutes, st = load_minutes(), cfg["strategy"]
    s = data.build_sessions(minutes, st["candle_minutes"], st["sma_period"], minute_of(st["entry_time"]), band)
    s = data.between(s, START, END)
    data.attach_options(s, FOLDER)
    s = [x for x in s if x.options]
    if need:
        checks.apply(s, minutes, need, candle_minutes=st["candle_minutes"], sma_period=st["sma_period"])
    return s


def scale(s) -> float:
    return older_data.TODAY / next(x for x in s.open if np.isfinite(x))


def in_todays_points(cfg: dict, factor: float) -> dict:
    """Dividing the points in the rules and multiplying the quantity is the same as multiplying every price."""
    t = cfg["risk"]["trailing"]
    return config.override(cfg, {"position": {"quantity": cfg["position"]["quantity"] * factor},
                                 "execution": {"slippage_points": cfg["execution"]["slippage_points"] / factor},
                                 "risk": {"trailing": {k: t[k] / factor for k in ("activation", "lock", "distance")}}})


def run(name: str) -> pd.DataFrame:
    cfg, band, need = versions()[name]
    sessions, out = sessions_for(cfg, band, need), []
    for slip in (0.5, 1.0):
        c = config.override(cfg, {"execution": {"slippage_points": slip}})
        for prices in ("of the time", "today's points"):
            skipped = 0
            for s in sessions:
                e = Engine(c if prices == "of the time" else in_todays_points(c, scale(s)))
                t = to_frame(e.run_day(s))
                skipped += e.skipped_entries
                out.append(pd.DataFrame({"date": s.date, "net": t.net if len(t) else [np.nan]}).assign(slippage=slip, prices=prices))
            print(name, slip, prices, "entries without a price:", skipped)
    return pd.concat(out, ignore_index=True).assign(rules=name)


def estimated() -> pd.DataFrame:
    """The same rules on the estimated weekly prices of older_data.py."""
    vix = older_data.load_vix()
    model, minutes, out = older_data.Model.fit(fast.load_market(), vix), load_minutes(), []
    for prices, level in (("of the time", None), ("today's points", older_data.TODAY)):
        mk = older_data.market(model, vix, minutes, START, END, level)
        for name, (signal, allow, rules) in older_data.versions(mk).items():
            for slip in (0.5, 1.0):
                t = fast.trades(mk, signal, fast.replace(rules, slip=slip), allow)[["date", "net"]]
                idle = pd.DataFrame({"date": mk.dates.difference(pd.DatetimeIndex(t.date))}).assign(net=np.nan)
                out.append(pd.concat([t, idle]).assign(slippage=slip, prices=prices, rules=name))
    return pd.concat(out, ignore_index=True)


def score(x: pd.DataFrame) -> dict:
    d, t = x.groupby("date").net.sum() / LAKH, x.net.dropna()
    eq = d.cumsum()
    return {"days": len(d), "net": d.sum(), "per_year": d.sum() / len(d) * 248, "worst_fall": (eq.cummax().clip(lower=0) - eq).max(),
            "win_rate": 100 * (t > 0).mean(), "trades": len(t), "t": d.mean() / d.std() * len(d) ** 0.5}


def main() -> None:
    with ProcessPoolExecutor(4) as pool:
        guess, real = pool.submit(estimated), list(pool.map(run, versions()))
        table = pd.concat([pd.concat(real).assign(source="real"), guess.result().assign(source="estimated")], ignore_index=True)
    have = pd.DatetimeIndex(sorted(table[table.source == "real"].date.unique()))
    left = pd.Series([int((have[(have >= d) & (have <= e)]).size) - 1 for d, e in zip(have, expiries(have))], have)
    table["left"] = table.date.map(left)
    table = table[table.left.notna()]
    before, last_week = table.date < WEEKLY_FROM, table.left <= 4
    rows = []
    for label, keep in {"monthly was the nearest expiry, Jan 2017 to Feb 2019": before,
                        "monthly instead of weekly, Feb 2019 to Dec 2020": ~before,
                        "last 5 days before a monthly expiry, 2017 to 2020": last_week,
                        "all days, 2017 to 2020": before | ~before}.items():
        for key, x in table[keep].groupby(["source", "prices", "slippage", "rules"], sort=False):
            if key[0] == "real" or "last 5" in label:
                rows.append({"days_used": label} | dict(zip(("source", "prices", "slippage", "rules"), key)) | score(x))
    out = pd.DataFrame(rows).round(2)
    out.to_csv(config.ROOT / "results/research/real_2017_2020.csv", index=False)
    print(out.to_string())


@nb.njit(parallel=True)
def by_day(index, paise, traded, base, rates, sig, prior, allow, leave, rules):
    """Net, trades and wins of each day, where every day has its own row of rules."""
    n = len(base)
    net, count, wins = np.zeros(n), np.zeros(n), np.zeros(n)
    for d in nb.prange(n):
        out, s = np.zeros((40, 10)), slice(d, d + 1)
        m = fast.simulate(index[s], paise[s], traded[s], base[s], rates[s], sig[s], prior[s], allow[s], leave[s], rules[d], out)
        net[d], count[d], wins[d] = out[:m, 8].sum(), m, (out[:m, 8] > 0).sum()
    return net, count, wins


def nearby() -> None:
    """Candle sizes, and the main changes averaged over the 54 nearby versions of wide_tests.py, on the real prices."""
    minutes = load_minutes()
    sessions = data.between(data.build_sessions(minutes, 30, 22, 60), START, END)
    data.attach_options(sessions, FOLDER)
    sessions = [s for s in sessions if s.options]
    mk = fast.pack(sessions, minutes)
    book, none = wide_tests.Book(mk), fast.nothing(mk)
    factor = np.array([scale(s) for s in sessions])
    in_points = [fast.FIELD[f] for f in ("stop", "activation", "lock", "distance", "slip")]
    final, need, band = fast.FINAL_TRAIL, wide_tests.NEED, wide_tests.BAND
    items = [(f"{c}-minute, {p} SMA, first entry 10:15", (c, p), band, need, 60, final)
             for c, p in ((30, 22), (5, 22), (5, 132), (15, 44), (30, 33), (60, 22))]
    for label, b, n, trail in (("final rules", band, need, final), ("no band", 0.0, need, final), ("no entry checks", band, 0, final),
                               ("trail +40/28/12", band, need, {}), ("refined version", 0.0, 0, {})):
        items += [(f"{label}, average of 54", g, b, n, e, trail) for g in wide_tests.SIGNALS for e in wide_tests.STARTS]
    rows = []
    for label, g, b, n, entry, trail in items:
        sig, allow = book.signal(*g, b), book.allow(*g, n)
        for prices, f in (("of the time", np.ones(len(factor))), ("today's points", factor)):
            for slip in (0.5, 1.0):
                rules = np.tile(fast.Rules(entry=entry, slip=slip, **trail).vector(), (len(f), 1))
                rules[:, in_points] /= f[:, None]
                rules[:, fast.FIELD["qty"]] *= f
                net, count, wins = by_day(mk.index, mk.paise, mk.traded, mk.base, mk.rates, *sig,
                                          fast.everything(mk) if allow is None else allow, none, rules)
                eq = np.cumsum(net) / LAKH
                rows.append({"version": label, "prices": prices, "slippage": slip, "net": eq[-1],
                             "worst_fall": (np.maximum(np.maximum.accumulate(eq), 0) - eq).max(),
                             "win_rate": 100 * wins.sum() / count.sum(), "trades": count.sum()})
    out = pd.DataFrame(rows).groupby(["version", "prices", "slippage"], sort=False).mean().round(2)
    out.to_csv(config.ROOT / "results/research/real_2017_2020_nearby.csv")
    print(out.to_string())


def expiries(days: pd.DatetimeIndex) -> list:
    """The last trading day up to each month's last Thursday, on or after each day."""
    ends = []
    for month in pd.period_range(days[0], days[-1], freq="M"):
        last = month.end_time.normalize()
        thursday = last - pd.Timedelta(days=(last.dayofweek - 3) % 7)
        ends.append(days[days <= thursday][-1])
    ends = pd.DatetimeIndex(sorted(set(ends)))
    return [ends[ends >= d][0] for d in days]


if __name__ == "__main__":
    nearby() if sys.argv[1:] == ["nearby"] else main()
