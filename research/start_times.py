"""First entry at 09:45, 10:15, 10:45 or 11:15, with and without the 3-of-4 entry checks. The limits are not re-tuned."""
import sys
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import filters  # noqa: E402
from nifty_sma import config, data  # noqa: E402
from nifty_sma.engine import Engine, minute_of, to_frame  # noqa: E402


def main() -> None:
    base = config.load()
    cfg = config.override(base, yaml.safe_load((config.ROOT / "config/refined.yaml").read_text()))
    minutes = data.load_minutes(config.ROOT / base["data"]["root"])
    minutes = minutes[(minutes.ts >= "2021-09-01") & (minutes.ts < "2026-11-14")].reset_index(drop=True)
    candles, books, rows = filters.candle_features(minutes), None, []
    for start in ("09:45", "10:15", "10:45", "11:15"):
        s = data.between(data.build_sessions(minutes, 30, 22, minute_of(start)), filters.START, filters.END)
        if books is None:
            data.attach_options(s, config.ROOT / base["data"]["options"])
            books = {x.date: x.options for x in s}
        for x in s:
            x.options = books[x.date]
        s = [x for x in s if x.options]
        days = pd.DatetimeIndex([x.date for x in s])
        periods = {"four_years": days[days >= "2022-11-14"], "year_before": days[days < "2022-11-14"],
                   "tune": days[days < filters.SPLIT], "check": days[days >= filters.SPLIT]}
        periods |= {f"year_{y}": days[(days >= f"{y}-11-14") & (days < f"{y + 1}-11-14")] for y in range(2022, 2026)}
        for slip in (0.5, 1.0):
            c = config.override(cfg, {"strategy": {"entry_time": start}, "execution": {"slippage_points": slip}})
            t = filters.describe(to_frame(Engine(c).run(s)), s, candles)
            for name, keep in (("all trades", t), ("3 of 4 checks", t[filters.passed(t) >= 3])):
                for p, ds in periods.items():
                    k = keep[keep.date.isin(ds)]
                    d = k.groupby("date").net.sum().reindex(ds, fill_value=0)
                    rows.append({"start": start, "slippage": slip, "trades_kept": name, "period": p}
                                | filters.score(k, ds) | {"worst_day": d.min() / filters.LAKH,
                                                          "t": d.mean() / d.std() * len(d) ** 0.5})
    table = pd.DataFrame(rows).round(2)
    table.to_csv(config.ROOT / "results/research/start_times.csv", index=False)
    keys = ["start", "trades_kept", "slippage"]
    print(table[table.period == "four_years"].drop(columns="period").to_string())
    print(table.pivot_table(index=keys, columns="period", values="net").to_string())
    print(table.pivot_table(index=keys, columns="period", values="fall").to_string())


if __name__ == "__main__":
    main()
