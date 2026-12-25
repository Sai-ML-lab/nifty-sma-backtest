"""Score the grid out of sample, train the daily configuration picker, and test position size.

Selection uses only days before each test quarter. Output is printed and saved to results/research/analysis.json.
"""
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rl_agent as rl  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "results/research"
LAKH = 1e5
CAPITAL = 32.0


def stats(x: np.ndarray) -> dict:
    eq = np.cumsum(x)
    return {"net_lakh": round(float(eq[-1]), 1), "t": round(float(x.mean() / x.std() * np.sqrt(len(x))), 2),
            "drawdown_lakh": round(float((np.maximum.accumulate(np.r_[0, eq])[1:] - eq).max()), 1)}


def folds(dates: np.ndarray):
    edges = np.arange(np.datetime64("2022-11"), np.datetime64("2026-12"), np.timedelta64(3, "M"))
    edges = edges.astype("datetime64[D]") + np.timedelta64(13, "D")
    for a, b in zip(edges[:-1], edges[1:]):
        yield np.flatnonzero(dates < a), np.flatnonzero((dates >= a) & (dates < b))


def overfitting(daily: np.ndarray, blocks: int = 10) -> float:
    """Probability of backtest overfitting: over all half/half splits of time, how often the best configuration
    on one half finishes below the median on the other."""
    sums = np.array([b.sum(axis=1) for b in np.array_split(daily, blocks, axis=1)])
    bad = []
    for half in itertools.combinations(range(blocks), blocks // 2):
        inside = sums[list(half)].sum(axis=0)
        outside = sums.sum(axis=0) - inside
        bad.append((outside < outside[inside.argmax()]).mean() < 0.5)
    return float(np.mean(bad))


def picker(daily: np.ndarray, context: np.ndarray, dates: np.ndarray, penalty: float) -> np.ndarray:
    """Contextual bandit: ridge estimate of each configuration's P&L for the day, take the best, or no trade.

    Every configuration's result is known each day, so there is nothing to explore."""
    out = np.zeros(len(dates))
    for train, test in folds(dates):
        mu, sd = context[train].mean(axis=0), context[train].std(axis=0) + 1e-9
        x, z = (context[train] - mu) / sd, (context[test] - mu) / sd
        y = daily[:, train].T
        w = np.linalg.solve(x.T @ x + penalty * np.eye(x.shape[1]), x.T @ (y - y.mean(axis=0)))
        shrink = len(train) / (len(train) + penalty)
        guess = y.mean(axis=0) * shrink + z @ w
        best = guess.argmax(axis=1)
        take = guess[np.arange(len(test)), best] > 0
        out[test] = np.where(take, daily[best, test], 0.0)
    return out


def main() -> None:
    z = np.load(OUT / "grid_daily.npz")
    dates, daily = z["dates"], z["daily"] / LAKH
    grid = pd.read_csv(OUT / "grid_configs.csv", index_col="id", keep_default_na=False)
    main_ = dates >= rl.FIRST_TEST
    total = daily[:, main_].sum(axis=1)
    grid["net"], grid["year_before"] = total, daily[:, ~main_].sum(axis=1)
    grid["drawdown"] = [stats(d)["drawdown_lakh"] for d in daily[:, main_]]
    grid.round(2).to_csv(OUT / "grid_results.csv")
    res = {"configs": len(grid), "share_profitable": round(float((total > 0).mean()), 3),
           "median_net": round(float(np.median(total)), 1), "best_in_hindsight": round(float(total.max()), 1)}
    print(grid.nlargest(8, "net").to_string())
    for c in ("candle", "sma", "trail", "cadence", "trade_loss", "reentry"):
        print(grid.groupby(c, sort=False)[["net", "year_before", "drawdown"]].median().round(1).T.to_string())

    picks, pick = np.zeros(len(dates)), []
    for train, test in folds(dates):
        best = daily[:, train].sum(axis=1).argmax()
        picks[test] = daily[best, test]
        pick.append(int(best))
    res["best_so_far_each_quarter"] = {**stats(picks[main_]), "different_picks": len(set(pick))}
    top = np.zeros(len(dates))
    for train, test in folds(dates):
        best = daily[:, train].sum(axis=1).argsort()[-50:]
        top[test] = daily[best][:, test].mean(axis=0)
    res["average_of_top_50_each_quarter"] = stats(top[main_])
    res["probability_of_overfitting"] = round(overfitting(daily), 2)

    arms = np.flatnonzero((grid.sma == 22) & (grid.candle == 30) & (grid.reentry == "next_flip"))
    mk = rl.load_market()
    assert np.array_equal(mk.dates, dates)
    first = mk.base[:, 0]
    context = np.column_stack([mk.dte == 0, mk.dte == 1, mk.dte, np.abs(first[:, 0]), first[:, 0], first[:, 1], first[:, 2]]).astype(float)
    res["daily_picker"] = {f"penalty_{p}": stats(picker(daily[arms], context, dates, p)[main_]) for p in (30, 300, 3000)}
    res["perfect_foresight_daily_pick"] = {"54_configs": stats(daily[arms][:, main_].max(axis=0)),
                                           "all_configs": stats(daily[:, main_].max(axis=0))}

    print(json.dumps(res, indent=1))
    (OUT / "analysis.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
