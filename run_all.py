"""Run every experiment and write results/. Usage: python run_all.py"""
from __future__ import annotations

import json
import shutil

import pandas as pd
import yaml

from nifty_sma import charts, config, experiments as ex, metrics

OUT = config.ROOT / "results"


def main() -> None:
    base = config.load()
    spec = yaml.safe_load((config.ROOT / "config" / "experiments.yaml").read_text())
    matrix = ex.matrix(base, spec)
    sens = {f"S-{k}": config.override(base, v) for k, v in spec["sensitivity"].items()}
    paths = {f"P-{k}": config.override(c, {"execution": {"intrabar_path": "favourable_first"}})
             for k, c in matrix.items() if "tick" in str(c["risk"])}
    lh = {k: str(v) for k, v in spec["earlier_year"].items()}
    older = {f"H-{k}": config.override(c, {"data": lh}) for k, c in {**matrix, "no_risk_rules": sens["S-no_risk_rules"]}.items()}
    cfgs = {**matrix, **sens, **paths, **older}

    report = ex.prepare(base, {c["strategy"]["sma_period"] for c in cfgs.values()})
    print("data:", {k: v for k, v in report.items() if k != "special_sessions"})
    runs = ex.run_many(cfgs)

    shutil.rmtree(OUT / "runs", ignore_errors=True)
    for name, (m, trades) in runs.items():
        ex.save(OUT / "runs", name, cfgs[name], m, trades, report)
    table = pd.DataFrame({n: m for n, (m, _) in runs.items()}).T
    table.index.name = "experiment"
    table.to_csv(OUT / "summary.csv", float_format="%.4f")
    runs["S-baseline"][1].to_csv(OUT / "baseline_trades.csv", index=False, float_format="%.2f")

    dates = [s.date for s in ex.sessions_for(base)]
    daily = pd.DataFrame({n: metrics.daily_net(runs[n][1], dates) for n in matrix})
    daily.to_csv(OUT / "daily_net.csv", float_format="%.2f", index_label="date")
    confirmed = [n for n in matrix if not n.endswith("i")]  # index-based trailing is a comparison only
    wf = ex.walk_forward(daily[confirmed], **spec["walk_forward"])
    wf.to_csv(OUT / "walk_forward.csv", index=False, float_format="%.0f")
    cut = pd.Timestamp(spec["split"]["train_end"])
    split = pd.DataFrame({"train_net": daily[daily.index <= cut].sum(), "test_net": daily[daily.index > cut].sum()})
    split.to_csv(OUT / "train_test_split.csv", float_format="%.0f", index_label="experiment")
    reg = ex.regimes(ex.sessions_for(base))
    by_month = daily.groupby(daily.index.to_period("M")).sum()
    r = pd.concat([reg[["trend", "volatility"]], by_month], axis=1)
    pd.concat({k: r.groupby(k)[list(matrix)].sum() for k in ("trend", "volatility")}).to_csv(
        OUT / "regimes.csv", float_format="%.0f", index_label=["by", "regime"])
    (OUT / "data_report.json").write_text(json.dumps(report, indent=2))
    charts.draw(OUT / "charts", table, daily, runs["S-baseline"][1], base["position"]["capital"])


if __name__ == "__main__":
    main()
