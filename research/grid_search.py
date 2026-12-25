"""Run every combination of the strategy's own settings and save each one's daily net P&L.

Only settings that already exist in the requirements are varied. Entry time, instrument, quantity, capital and
the 5% daily limit stay fixed. Output: results/research/grid_daily.npz and grid_configs.csv.
"""
import itertools
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nifty_sma import config, data, metrics  # noqa: E402
from nifty_sma.engine import Engine, minute_of, to_frame  # noqa: E402

START, END = "2021-11-17", "2026-11-13"
CANDLES = (15, 30, 60)
SMAS = (14, 18, 22, 26, 34)
TRAILS = {"none": None, "30/10": (30, 20, 10), "40/12": (40, 28, 12), "45/12": (45, 33, 12),
          "60/20": (60, 40, 20), "100/10": (100, 90, 10)}
CADENCES = ("tick", 5, 15)
TRADE_LOSS = (0.01, 0.02, 0.04)
REENTRY = ("next_flip", "none")
SESSIONS: dict = {}


def settings() -> pd.DataFrame:
    rows = itertools.product(CANDLES, SMAS, TRAILS, CADENCES, TRADE_LOSS, REENTRY)
    return pd.DataFrame(rows, columns=["candle", "sma", "trail", "cadence", "trade_loss", "reentry"], dtype=object)


def build(base: dict, r) -> dict:
    trail = {"enabled": False}
    if TRAILS[r.trail]:
        a, k, d = TRAILS[r.trail]
        trail = {"activation": a, "lock": k, "distance": d, "update_cadence": r.cadence, "trigger_cadence": r.cadence}
    return config.override(base, {
        "strategy": {"candle_minutes": r.candle, "sma_period": r.sma,
                     "after_trade_stop": r.reentry, "after_trailing_stop": r.reentry},
        "risk": {"trade_loss": {"pct": r.trade_loss, "cadence": r.cadence}, "daily_loss": {"cadence": r.cadence},
                 "trailing": trail}})


def run(cfg: dict) -> np.ndarray:
    sessions = SESSIONS[cfg["strategy"]["candle_minutes"], cfg["strategy"]["sma_period"]]
    trades = to_frame(Engine(cfg).run(sessions))
    return metrics.daily_net(trades, [s.date for s in sessions]).to_numpy(np.float32)


def main() -> None:
    base = config.load()
    minutes = data.load_minutes(config.ROOT / base["data"]["root"])
    minutes = minutes[(minutes.ts >= "2021-09-01") & (minutes.ts < "2026-11-14")].reset_index(drop=True)
    entry = minute_of(base["strategy"]["entry_time"])
    books: dict = {}
    for c, p in itertools.product(CANDLES, SMAS):
        s = data.between(data.build_sessions(minutes, c, p, entry), START, END)
        if not books:
            data.attach_options(s, config.ROOT / base["data"]["options"])
            books = {x.date: x.options for x in s}
        for x in s:
            x.options = books[x.date]
        SESSIONS[c, p] = [x for x in s if x.options]
    grid = settings()
    cfgs = [build(base, r) for r in grid.itertuples()]
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as pool:
        daily = np.array(list(pool.map(run, cfgs, chunksize=6)))
    out = config.ROOT / "results/research"
    dates = np.array([s.date for s in SESSIONS[30, 22]], dtype="datetime64[D]")
    np.savez_compressed(out / "grid_daily.npz", daily=daily, dates=dates)
    grid.to_csv(out / "grid_configs.csv", index_label="id")
    print(len(grid), "configurations,", len(dates), "days")


if __name__ == "__main__":
    main()
