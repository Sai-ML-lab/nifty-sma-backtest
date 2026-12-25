"""Compare "tick" results rebuilt from 1-minute candles with a replay on 15-second candles.

It covers index prices (futures mode) only. 15-second data exists only from September 2026, so this checks the method on a short window.
"""
import sys
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nifty_sma import config, data, experiments as ex  # noqa: E402
from nifty_sma.data import Session  # noqa: E402
from nifty_sma.engine import Engine, to_frame  # noqa: E402

base = config.override(config.load(), {"position": {"instrument": "futures"}, "execution": {"slippage_points": 1.0}})
spec = yaml.safe_load((config.ROOT / "config" / "experiments.yaml").read_text())
root = config.ROOT / base["data"]["root"]
fine = pd.concat([pd.read_csv(f) for f in sorted(root.glob("15sec/*/*.csv"))], ignore_index=True)
fine["ts"] = pd.to_datetime(fine.Timestamp)
fine = fine.drop_duplicates("ts").sort_values("ts")
minute = {s.date: s for s in data.build_sessions(data.load_minutes(root))}

pairs = []
for d, g in fine.groupby(fine.ts.dt.normalize()):
    if d not in minute or len(g) < 1490:
        continue
    slot = (((g.ts - d).dt.total_seconds() - 555 * 60) // 15).astype(int)
    m = g.set_index(slot)[["Open", "High", "Low", "Close"]].reindex(range(1500))
    close = m.Close.ffill()
    m = m.apply(lambda c: c.fillna(close))
    s = minute[d]
    pairs.append((s, Session(d, m.Open.tolist(), m.High.tolist(), m.Low.tolist(), close.tolist(),
                             {k * 4: v for k, v in s.signal.items()}, s.prior_signal)))

print(f"{len(pairs)} days, {pairs[0][0].date:%Y-%m-%d} to {pairs[-1][0].date:%Y-%m-%d}; gross points per day")
rows = []
for name in ("T1", "T2", "T3"):
    c = config.override(config.override(base, ex.trailing_change(spec["trailing"][name])),
                        ex.cadence_change(spec["cadences"]["A"]))
    row = {"config": f"{name}-A"}
    for path in ("adverse_first", "favourable_first"):
        cp = config.override(c, {"execution": {"intrabar_path": path}})
        row[f"1min_{path}"] = to_frame(Engine(cp).run([a for a, _ in pairs])).gross_points.sum() / len(pairs)
        e = Engine(cp)
        e.entry_minute, e.end_minute, e.candle = e.entry_minute * 4, e.end_minute * 4, e.candle * 4
        row[f"15sec_{path}"] = to_frame(e.run([b for _, b in pairs])).gross_points.sum() / len(pairs)
    rows.append(row)
print(pd.DataFrame(rows).round(2).to_string(index=False))
