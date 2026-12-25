"""Stress the refined configuration, then test what position size the reported Rs 2.5 crore would need."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nifty_sma import config, data, metrics  # noqa: E402
from nifty_sma.engine import Engine, minute_of, to_frame  # noqa: E402

LAKH, CAPITAL, TARGET = 1e5, 32.0, 250.0


def sizing(daily: pd.Series, multiple: float) -> dict:
    """Fixed: the same quantity throughout. Compounded: quantity grows and shrinks with the account."""
    fixed = CAPITAL + (multiple * daily).cumsum()
    grown = CAPITAL * (1 + multiple * daily / CAPITAL).clip(lower=0).cumprod()
    top = grown.cummax().clip(lower=CAPITAL)
    return {"multiple": multiple, "fixed_end": round(fixed.iloc[-1], 1),
            "fixed_worst_fall": round((fixed.cummax().clip(lower=CAPITAL) - fixed).max(), 1),
            "worst_day": round(multiple * daily.min(), 1), "compounded_end": round(grown.iloc[-1], 1),
            "compounded_worst_fall_pct": round(100 * (1 - grown / top).max(), 1)}


def main() -> None:
    base = config.load()
    refined = config.override(base, yaml.safe_load((config.ROOT / "config/refined.yaml").read_text()))
    minutes = data.load_minutes(config.ROOT / base["data"]["root"])
    minutes = minutes[(minutes.ts >= "2021-09-01") & (minutes.ts < "2026-11-14")].reset_index(drop=True)
    sessions = data.between(data.build_sessions(minutes, 30, 22, minute_of("10:15")), "2021-11-17", "2026-11-13")
    data.attach_options(sessions, config.ROOT / base["data"]["options"])
    sessions = [s for s in sessions if s.options]

    variants = {"baseline": base, "refined": refined}
    for slip in (0.0, 0.25, 1.0, 1.5):
        variants[f"refined, slippage {slip}"] = config.override(refined, {"execution": {"slippage_points": slip}})
    variants["refined, no slippage or charges"] = config.override(
        refined, {"execution": {"slippage_points": 0.0}, "costs": {"enabled": False}})
    variants["refined, other price path"] = config.override(refined, {"execution": {"intrabar_path": "favourable_first"}})
    variants["refined, 1 minute late"] = config.override(refined, {"execution": {"delay_minutes": 1}})
    rows, daily = {}, {}
    for name, cfg in variants.items():
        trades = to_frame(Engine(cfg).run(sessions))
        d = metrics.daily_net(trades, [s.date for s in sessions]) / LAKH
        d.index = pd.to_datetime(d.index)
        x = daily[name] = d["2022-11-14":]
        eq = x.cumsum()
        kept = trades[pd.to_datetime(trades["date"]) >= "2022-11-14"]
        rows[name] = {"net": x.sum(), "drawdown": (eq.cummax().clip(lower=0) - eq).max(), "worst_day": x.min(),
                      "t": x.mean() / x.std() * len(x) ** 0.5, "trades": len(kept),
                      "year_before": d[:"2022-11-13"].sum(), "last_year": d["2025-11-14":].sum()}
    table = pd.DataFrame(rows).T.round(2)
    table.to_csv(config.ROOT / "results/research/refined.csv", index_label="variant")
    print(table.to_string())
    size = {}
    for name in ("refined", "refined, slippage 1.0"):
        need = (TARGET - CAPITAL) / daily[name].sum()
        size[name] = [sizing(daily[name], m) for m in (1, 2, 3, 4, round(need, 1))]
        print(name, pd.DataFrame(size[name]).to_string(), sep="\n")
    (config.ROOT / "results/research/sizing.json").write_text(json.dumps(size, indent=1))


if __name__ == "__main__":
    main()
