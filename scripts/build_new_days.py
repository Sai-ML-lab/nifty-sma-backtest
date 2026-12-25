"""Turn the full option chains published after 13 Nov 2026 into the same daily files as build_options.py.

These days came out after every rule was chosen, so they go to their own folder and serve only as a last test. Each
day uses the nearest expiry, like the strategy does. Strikes further than 1,500 points from the day's prices are left out.

Output data/processed/options_new/<date>.npz
"""
import gzip
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data/raw/dhan-options/live"
OUT = ROOT / "data/processed/options_new"
AFTER = np.datetime64("2026-11-13")
FIELDS = ("open", "high", "low", "close")
MINUTES = 375


def main() -> None:
    chains = {}  # (day, expiry) -> [kind, strike, minute, prices]
    for path in sorted(SRC.glob("NIFTY_*.json.gz")):
        expiry = np.datetime64(re.search(r"NIFTY_(\d{4}-\d\d-\d\d)_", path.name)[1])
        with gzip.open(path) as f:
            contracts = json.load(f)["contracts"].values()
        days = {}
        for c in contracts:
            s = c["data"]
            if not s.get("timestamp"):
                continue
            ts = np.asarray(s["timestamp"], dtype=np.int64) + 330 * 60  # to India time
            price = np.array([s[k] for k in FIELDS], dtype=float).T
            minute = ts % 86400 // 60 - 555
            ok = (minute >= 0) & (minute < MINUTES) & (price > 0).all(1)
            ok &= (price[:, 1] >= price.max(1)) & (price[:, 2] <= price.min(1))
            day = ts // 86400
            for d in np.unique(day[ok]):
                m = ok & (day == d)
                days.setdefault(np.datetime64(int(d), "D"), []).append(
                    (0 if c["type"] == "CE" else 1, float(c["strike"]), minute[m], price[m]))
        for d, rows in days.items():
            if d > AFTER and d <= expiry and len(rows) > len(chains.get((d, expiry), [])):
                chains[d, expiry] = rows
    if not chains:
        sys.exit(f"no option files under {SRC}; run scripts/fetch_data.sh")
    OUT.mkdir(parents=True, exist_ok=True)
    for d in sorted({d for d, _ in chains}):
        expiry = min(e for day, e in chains if day == d)
        rows = chains[d, expiry]
        call = {k: p[0, 0] for kind, k, _, p in rows if kind == 0}
        put = {k: p[0, 0] for kind, k, _, p in rows if kind == 1}
        atm = min(set(call) & set(put), key=lambda k: abs(call[k] - put[k]))
        strikes = np.array(sorted({k for _, k, _, _ in rows if abs(k - atm) <= 1500}))
        prices = np.full((2, len(strikes), MINUTES, 4), np.nan, dtype=np.float32)
        for kind, k, minute, p in rows:
            if abs(k - atm) <= 1500:
                prices[kind, np.searchsorted(strikes, k), minute] = p
        np.savez_compressed(OUT / f"{d}.npz", strikes=strikes, prices=prices)
        print(d, "expiry", expiry, "strikes", len(strikes), f"{strikes[0]:.0f} to {strikes[-1]:.0f}")


if __name__ == "__main__":
    main()
