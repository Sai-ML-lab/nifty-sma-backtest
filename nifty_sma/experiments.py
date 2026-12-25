"""Run experiments and save everything needed to repeat them."""
from __future__ import annotations

import json
import os
import platform
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

from . import __version__, config, data, metrics, whipsaw
from .engine import Engine, minute_of, to_frame

_SESSIONS: dict[int, list] = {}  # by SMA period; inherited by worker processes


def prepare(cfg: dict, periods: set[int]) -> dict:
    root = config.ROOT / cfg["data"]["root"]
    minutes = data.load_minutes(root)
    report = data.validate(minutes)
    report["source_commit"] = data.source_version(root)
    st = cfg["strategy"]
    for p in periods:
        _SESSIONS[p] = data.build_sessions(minutes, st["candle_minutes"], p, minute_of(st["entry_time"]))
        data.attach_options(_SESSIONS[p], config.ROOT / cfg["data"]["options"])
    # Every run, futures included, uses the same days: those with option prices.
    first = min(s.date for s in sessions_in(cfg) if s.options)
    gaps = [s.date for s in sessions_in(cfg) if not s.options and s.date > first]
    report["days_without_option_prices"] = [f"{d:%Y-%m-%d}" for d in gaps]
    return report


def sessions_in(cfg: dict) -> list:
    return data.between(_SESSIONS[cfg["strategy"]["sma_period"]], cfg["data"]["start"], cfg["data"]["end"])


def sessions_for(cfg: dict) -> list:
    return [s for s in sessions_in(cfg) if s.options]


def run_one(cfg: dict) -> tuple[dict, pd.DataFrame]:
    sessions = sessions_for(cfg)
    engine = Engine(cfg)
    trades = to_frame(engine.run(sessions))
    dates = [s.date for s in sessions]
    m = metrics.summarise(trades, dates, cfg["position"]["capital"])
    m.update(whipsaw.summarise(trades, sessions, reentry_cost=2 * cfg["execution"]["slippage_points"]))
    m["days"] = len(dates)
    m["skipped_entries"] = engine.skipped_entries
    m["days_traded"] = int(trades.date.nunique())
    return m, trades


def run_many(cfgs: dict[str, dict]) -> dict[str, tuple[dict, pd.DataFrame]]:
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as pool:
        return dict(zip(cfgs, pool.map(run_one, cfgs.values())))


def code_version() -> str:
    git = lambda *a: subprocess.run(["git", "-C", str(config.ROOT), *a], capture_output=True, text=True).stdout.strip()
    dirty = "-modified" if git("status", "--porcelain", "--", "nifty_sma", "config") else ""
    return f"{__version__}+{git('rev-parse', '--short', 'HEAD') or 'nogit'}{dirty}"


def save(out: Path, name: str, cfg: dict, m: dict, trades: pd.DataFrame, data_report: dict) -> None:
    d = out / f"{name}-{config.fingerprint(cfg)}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    trades.to_csv(d / "trades.csv", index=False, float_format="%.4f")
    record = {"experiment_id": d.name, "code": code_version(), "python": platform.python_version(),
              "data": data_report, "results": m}
    (d / "result.json").write_text(json.dumps(record, indent=2, default=str))


def trailing_change(t: dict) -> dict:
    return {"risk": {"trailing": dict(t)}}


def cadence_change(c: dict) -> dict:
    return {"risk": {"trade_loss": {"cadence": c["trade"]}, "daily_loss": {"cadence": c["daily"]},
                     "trailing": {"update_cadence": c["trail"], "trigger_cadence": c.get("trail_trigger", c["trail"])}}}


def matrix(base: dict, spec: dict) -> dict[str, dict]:
    return {f"{t}-{c}{suffix}": config.override(config.override(base, trailing_change({**tv, "basis": basis})), cadence_change(cv))
            for suffix, basis in (("", "premium"), ("i", "index"))
            for t, tv in spec["trailing"].items() for c, cv in spec["cadences"].items()}


def walk_forward(daily: pd.DataFrame, train_months: int, test_months: int) -> pd.DataFrame:
    """Pick the configuration with the best net P&L in each training window; record the next window.

    Runs carry no state between days, so slicing daily P&L equals re-running each window.
    """
    rows, start = [], daily.index[0].normalize()
    while True:
        mid = start + pd.DateOffset(months=train_months)
        end = mid + pd.DateOffset(months=test_months)
        train, test = daily[(daily.index >= start) & (daily.index < mid)], daily[(daily.index >= mid) & (daily.index < end)]
        if test.empty:
            break
        best = train.sum().idxmax()
        rows.append({"test_start": mid, "test_end": test.index[-1], "chosen": best,
                     "train_net": train[best].sum(), "test_net": test[best].sum(),
                     "test_net_all_configs_mean": test.sum().mean()})
        start += pd.DateOffset(months=test_months)
    return pd.DataFrame(rows)


def regimes(sessions: list) -> pd.DataFrame:
    """Label each month from the index itself. Used only to describe results after the fact."""
    d = pd.DataFrame({"close": [s.close[-1] for s in sessions],
                      "range": [(max(s.high) - min(s.low)) / s.open[0] for s in sessions]},
                     index=pd.DatetimeIndex([s.date for s in sessions]))
    m = d.groupby(d.index.to_period("M")).agg(close=("close", "last"), first=("close", "first"), range=("range", "mean"))
    m["ret"] = m.close / m.close.shift().fillna(m["first"]) - 1
    m["trend"] = pd.cut(m.ret, [-1, -0.02, 0.02, 1], labels=["bearish", "sideways", "bullish"]).astype(str)
    m["volatility"] = (m.range > m.range.median()).map({True: "high", False: "low"})
    return m
