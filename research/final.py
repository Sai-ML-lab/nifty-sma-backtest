"""Run the final rules (config/final.yaml) in the main engine: stress cases, a hedge, position size, and new days."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nifty_sma import checks, config, data, metrics  # noqa: E402
from nifty_sma.costs import CostModel  # noqa: E402
from nifty_sma.engine import Engine, minute_of, to_frame  # noqa: E402
from rl_agent import days_to_expiry  # noqa: E402

LAKH = 1e5
OUT = config.ROOT / "results/research"
HEDGE_SLIPPAGE = 0.25  # points a side; these options cost about 11 points


def load_sessions(cfg: dict, filters: dict, start: str, end: str, folder: Path) -> list:
    minutes = data.load_minutes(config.ROOT / cfg["data"]["root"])
    first = pd.Timestamp(start) - pd.Timedelta(days=120)
    minutes = minutes[(minutes.ts >= first) & (minutes.ts < pd.Timestamp(end) + pd.Timedelta(days=1))].reset_index(drop=True)
    st = cfg["strategy"]
    s = data.build_sessions(minutes, st["candle_minutes"], st["sma_period"], minute_of(st["entry_time"]), filters["sma_band_pct"])
    s = data.between(s, start, end)
    data.attach_options(s, folder)
    s = [x for x in s if x.options]
    checks.apply(s, minutes, filters["checks_needed"], candle_minutes=st["candle_minutes"], sma_period=st["sma_period"])
    return s


def hedge(trades: pd.DataFrame, sessions: list, width: int, costs: CostModel) -> pd.Series:
    """Net result of buying the option `width` points further out with every sale and selling it at the exit."""
    books, out = {s.date: s for s in sessions}, []
    for t in trades.itertuples():
        c = books[t.date].candles(t.kind, t.strike + (width if t.kind == data.CALL else -width))
        by_stop = t.exit_reason in ("trade_loss", "daily_loss", "trailing_stop")
        buy = c[0][t.entry_minute] if c else np.nan
        sell = (c[3][t.exit_minute - 1] if by_stop else c[0][t.exit_minute]) if c else np.nan
        buy, sell, on = buy + HEDGE_SLIPPAGE, max(sell - HEDGE_SLIPPAGE, 0.05), t.date.date()
        out.append((sell - buy) * t.qty - sum(costs.order(1, buy, t.qty, on)) - sum(costs.order(-1, sell, t.qty, on)))
    return pd.Series(out, trades.index)


def score(trades: pd.DataFrame, sessions: list, start: str) -> dict:
    d = metrics.daily_net(trades, [s.date for s in sessions]) / LAKH
    d.index = pd.to_datetime(d.index)
    x = d[start:]
    equity, kept = x.cumsum(), trades[pd.to_datetime(trades.date) >= start]
    return {"net": x.sum(), "worst_fall": (equity.cummax().clip(lower=0) - equity).max(), "worst_day": x.min(),
            "win_rate": 100 * (kept.net > 0).mean(), "trades": len(kept), "t": x.mean() / x.std() * len(x) ** 0.5}


def main() -> None:
    base = config.load()
    rules = yaml.safe_load((config.ROOT / "config/final.yaml").read_text())
    filters = rules.pop("filters")
    cfg = config.override(base, rules)
    sessions = load_sessions(cfg, filters, "2021-11-17", "2026-11-13", config.ROOT / base["data"]["options"])
    costs = CostModel(True, base["costs"]["brokerage_per_order"])
    days = [s.date for s in sessions]
    expiry_days = {d for d, left in zip(days, days_to_expiry(days)) if left == 0}

    def slip(points):
        return {"execution": {"slippage_points": points}}
    cases = {"final rules": {}, "slippage 0": slip(0.0), "slippage 1.0": slip(1.0), "slippage 1.5": slip(1.5),
             "other price path in a minute": {"execution": {"intrabar_path": "favourable_first"}},
             "every fill one minute late": {"execution": {"delay_minutes": 1}},
             "1,950 units": {"position": {"quantity": 1950}, "risk": {"trade_loss": {"pct": 0.015}}},
             "2,600 units": {"position": {"quantity": 2600}, "risk": {"trade_loss": {"pct": 0.02}}}}
    cases |= {f"{k}, slippage 1.0": config_merge(cases[k], slip(1.0)) for k in ("1,950 units", "2,600 units")}
    rows = {}
    for name, change in cases.items():
        t = to_frame(Engine(config.override(cfg, change)).run(sessions))
        rows[name] = score(t, sessions, "2022-11-14") | {"year_before": t.net[t.date < "2022-11-14"].sum() / LAKH}
        on_expiry = t.date.isin(expiry_days)
        if name == "final rules":
            k = t[on_expiry & (t.date >= "2022-11-14")]
            print(f"expiry days: net {k.net.sum() / LAKH:.1f}, win rate {100 * (k.net > 0).mean():.0f}%, trades {len(k)}")
            t.to_csv(OUT / "final_rules_trades.csv", index=False, float_format="%.2f")
            for y in range(2021, 2026):
                k = t[(t.date >= f"{y}-11-14") & (t.date < f"{y + 1}-11-14")]
                print(f"Nov {y} to Nov {y + 1}: net {k.net.sum() / LAKH:.1f}, win rate {100 * (k.net > 0).mean():.0f}%, trades {len(k)}")
        if "units" in name or name in ("final rules", "slippage 1.0"):
            extra = hedge(t, sessions, 500, costs)
            for label, use in {"": True, " on expiry days only": on_expiry}.items():
                h = t.assign(net=t.net + extra * use)
                rows[f"{name}, hedge 500 points away{label}"] = (score(h, sessions, "2022-11-14") |
                                                                 {"year_before": h.net[h.date < "2022-11-14"].sum() / LAKH})
    table = pd.DataFrame(rows).T.round(2)
    table.to_csv(OUT / "final_rules.csv", index_label="case")
    print(table.to_string())

    new = config.ROOT / "data/processed/options_new"
    if any(new.glob("*.npz")):
        s = load_sessions(cfg, filters, "2026-11-14", "2026-12-04", new)
        rows = {f"slippage {p}": score(to_frame(Engine(config.override(cfg, slip(p))).run(s)), s, "2026-11-14") for p in (0.5, 1.0)}
        table = pd.DataFrame(rows).T.round(2)
        table.to_csv(OUT / "final_rules_new_days.csv", index_label="case")
        print(len(s), "days after the rules were chosen")
        print(table.to_string())


def config_merge(a: dict, b: dict) -> dict:
    return {k: {**a.get(k, {}), **b.get(k, {})} for k in {**a, **b}}


if __name__ == "__main__":
    main()
