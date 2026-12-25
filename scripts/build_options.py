"""Turn the ATM-relative option files into one compact file per day, indexed by fixed strike.

The source gives, for each minute, the options at ATM and up to 10 strikes either side, where ATM moves with the
index. Each row carries its real strike, so a fixed strike can be followed through the day.

Output data/processed/options/<date>.npz: `strikes`, and `prices` with axes
[call, put] x strike x minute from 09:15 x [open, high, low, close]. Missing minutes are NaN.
"""
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data/raw/dhan-options/rolling"
OUT = ROOT / "data/processed/options"
MINUTES = 375
FIELDS = ("open", "high", "low", "close")


def convert(path: Path) -> list[str]:
    with gzip.open(path) as f:
        series = json.load(f)["series"]
    parts = {"day": [], "minute": [], "kind": [], "strike": [], "price": []}
    for name, s in series.items():
        if not s.get("timestamp"):
            continue
        ts = np.asarray(s["timestamp"], dtype=np.int64) + 330 * 60  # to India time
        parts["day"].append(ts // 86400)
        parts["minute"].append(ts % 86400 // 60 - 555)
        parts["kind"].append(np.full(len(ts), 0 if name.endswith("CALL") else 1))
        parts["strike"].append(np.asarray(s["strike"], dtype=float))
        parts["price"].append(np.array([s[f] for f in FIELDS], dtype=float).T)
    if not parts["day"]:
        return []
    day, minute, kind, strike, price = (np.concatenate(v) for v in parts.values())
    ok = (minute >= 0) & (minute < MINUTES) & (strike > 0) & (price > 0).all(axis=1)
    ok &= (price[:, 1] >= price.max(axis=1)) & (price[:, 2] <= price.min(axis=1))
    written = []
    for d in np.unique(day[ok]):
        m = ok & (day == d)
        strikes = np.unique(strike[m])
        prices = np.full((2, len(strikes), MINUTES, 4), np.nan, dtype=np.float32)
        prices[kind[m], np.searchsorted(strikes, strike[m]), minute[m]] = price[m]
        name = str(np.datetime64(int(d), "D"))
        np.savez_compressed(OUT / f"{name}.npz", strikes=strikes, prices=prices)
        written.append(name)
    return written


def main() -> None:
    files = sorted(SRC.glob("NIFTY_*.json.gz"))
    if not files:
        sys.exit(f"no option files under {SRC}; run scripts/fetch_data.sh")
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        days = [d for part in pool.map(convert, files, chunksize=8) for d in part]
    days = set(days)  # a few days are in two source files, with identical prices
    print(f"{len(days)} days, {min(days)} to {max(days)}")


if __name__ == "__main__":
    main()
