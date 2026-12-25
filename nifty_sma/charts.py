"""Static charts for the report, drawn from the files in results/."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from . import metrics

INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
COLORS = {"T1": "#257de0", "T2": "#f47230", "T3": "#00b894"}  # colour follows the trailing config
GAIN, LOSS = "#257de0", "#ec4647"
DIVERGING = LinearSegmentedColormap.from_list("d", [LOSS, "#f0f0f0", GAIN])
LAKH = 1e5
CADENCE = {"A": "A\ntick", "B": "B\n1 min", "C": "C\n5 min", "D": "D\n15 min",
           "E": "E\ntrail 15,\nrest tick", "F": "F\nresting\nstop"}

plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.edgecolor": GRID, "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "figure.dpi": 130, "savefig.bbox": "tight"})


def _save(fig, out: Path, name: str) -> None:
    fig.savefig(out / f"{name}.png")
    plt.close(fig)


def _grouped(ax, table: pd.DataFrame, col: str, scale: float = 1.0) -> None:
    for k, t in enumerate(COLORS):
        vals = [table.loc[f"{t}-{c}", col] / scale for c in CADENCE]
        ax.bar(np.arange(len(CADENCE)) + (k - 1) * 0.27, vals, 0.24, color=COLORS[t], label=t)
    ax.set_xticks(range(len(CADENCE)), CADENCE.values())
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, ncol=3, loc="upper left", bbox_to_anchor=(0, -0.24))


def draw(out: Path, table: pd.DataFrame, daily: pd.DataFrame, base: pd.DataFrame, capital: float) -> None:
    out.mkdir(parents=True, exist_ok=True)
    dates = list(daily.index)
    lines = {t: capital + daily[f"{t}-D"].cumsum() for t in COLORS}

    fig, ax = plt.subplots(figsize=(8, 4))
    for t, e in lines.items():
        ax.plot(e.index, e / LAKH, color=COLORS[t], lw=1.8, label=t)
    ax.axhline(capital / LAKH, color=INK, lw=1)
    ax.annotate("Starting capital", (dates[-1], capital / LAKH), xytext=(0, -12), textcoords="offset points",
                ha="right", fontsize=9, color=MUTED)
    ax.set(title="Equity after costs, 15-minute monitoring", ylabel="₹ lakh")
    ax.legend(frameon=False, ncol=3)
    _save(fig, out, "01_equity")

    fig, ax = plt.subplots(figsize=(8, 3.2))
    dd, _ = metrics.drawdown(lines["T3"], capital)
    ax.fill_between(dd.index, dd / LAKH, color=COLORS["T3"], alpha=0.35, lw=0)
    ax.plot(dd.index, dd / LAKH, color=COLORS["T3"], lw=1.5)
    ax.set(title="Baseline drawdown from peak", ylabel="₹ lakh")
    _save(fig, out, "02_drawdown")

    m = metrics.monthly_returns(base, dates, capital) * 100
    lim = np.nanmax(np.abs(m.to_numpy()))
    fig, ax = plt.subplots(figsize=(8, 2.8))
    ax.imshow(m, cmap=DIVERGING, vmin=-lim, vmax=lim, aspect="auto")
    for (r, c), v in np.ndenumerate(m.to_numpy()):
        if not np.isnan(v):
            ax.text(c, r, f"{v:.0f}", ha="center", va="center", fontsize=9, color="white" if abs(v) > 0.7 * lim else INK)
    ax.set_xticks(range(12), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())
    ax.set_yticks(range(len(m)), m.index)
    ax.grid(False)
    ax.set_title("Baseline monthly net return, % of starting capital")
    _save(fig, out, "03_monthly_returns")

    y = metrics.yearly_net(base, dates) / LAKH
    gross = (base.gross_points * base.qty).groupby(base.date.dt.year).sum() / LAKH
    fig, ax = plt.subplots(figsize=(8, 3.6))
    x = np.arange(len(y))
    ax.bar(x - 0.19, gross, 0.35, color="#b8b8b8", label="Before costs")
    ax.bar(x + 0.19, y, 0.35, color=COLORS["T3"], label="After costs")
    for i, (g, n) in enumerate(zip(gross, y)):
        for dx, v in ((-0.19, g), (0.19, n)):
            ax.text(i + dx, v, f"{v:.0f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=9)
    ax.axhline(0, color=INK, lw=1)
    ax.set_xticks(x, [f"{k}\n(part)" if k in (y.index[0], y.index[-1]) else k for k in y.index])
    ax.grid(axis="x", visible=False)
    ax.set(title="Baseline profit by year", ylabel="₹ lakh")
    ax.legend(frameon=False)
    _save(fig, out, "04_yearly")

    fig, ax = plt.subplots(figsize=(8, 3.4))
    bins = np.arange(-2.5, 2.01, 0.125)
    v = base.net / LAKH
    ax.hist(v[v <= 0], bins, color=LOSS, rwidth=0.92, label="Losing")
    ax.hist(v[v > 0], bins, color=GAIN, rwidth=0.92, label="Winning")
    ax.set(title="Baseline P&L per trade", xlabel="Net ₹ lakh", ylabel="Trades")
    ax.legend(frameon=False)
    _save(fig, out, "05_trade_distribution")

    fig, ax = plt.subplots(figsize=(8, 3.6))
    _grouped(ax, table, "profit_factor")
    ax.axhline(1, color=INK, lw=1)
    ax.text(5.45, 1.13, "line: break-even", ha="right", va="bottom", fontsize=9, color=MUTED)
    ax.set(title="Profit factor after costs", ylim=(0, 1.25))
    _save(fig, out, "06_profit_factor")

    fig, ax = plt.subplots(figsize=(8, 3.6))
    _grouped(ax, table, "net_profit", LAKH)
    ax.axhline(0, color=INK, lw=1)
    ax.set(title="Net profit over four years, by monitoring cadence", ylabel="₹ lakh")
    _save(fig, out, "07_cadence")

    fig, axes = plt.subplots(1, 3, figsize=(9, 3), sharex=True)
    for ax, (col, title, scale) in zip(axes, [("net_profit", "Net profit, ₹ lakh", LAKH),
                                              ("win_rate", "Win rate, %", 0.01),
                                              ("avg_giveback_points", "Profit given back, points", 1)]):
        for i, t in enumerate(COLORS):
            val = table.loc[f"{t}-D", col] / scale
            ax.bar(i, val, 0.6, color=COLORS[t])
            ax.text(i, val, f"{val:.0f}", ha="center", va="bottom" if val > 0 else "top", fontsize=9)
        ax.set_xticks(range(3), COLORS)
        ax.set_title(title, fontsize=10)
        ax.margins(y=0.15)
        ax.grid(axis="x", visible=False)
    fig.suptitle("Trailing-stop settings, 15-minute monitoring", x=0.07, ha="left", fontweight="bold")
    fig.tight_layout()
    _save(fig, out, "08_trailing")

    fig, ax = plt.subplots(figsize=(8, 3.6))
    _grouped(ax, table, "trail_whipsaw_rate_60", 0.01)
    ax.set(title="Trailing-stop exits followed by a new best price within 60 minutes", ylabel="% of exits")
    _save(fig, out, "09_whipsaw")

    fig, ax = plt.subplots(figsize=(8, 4))
    for t in COLORS:
        rows = table.loc[[f"{t}-{c}" for c in CADENCE]]
        ax.scatter(rows.max_drawdown / LAKH, rows.net_profit / LAKH, s=70, color=COLORS[t], edgecolor="white", label=t)
        for n, r in rows.iterrows():
            ax.annotate(n[-1], (r.max_drawdown / LAKH, r.net_profit / LAKH), xytext=(6, 3),
                        textcoords="offset points", fontsize=8, color=MUTED)
    ax.set(title="Risk and return (letters are cadences)", xlabel="Maximum drawdown, ₹ lakh", ylabel="Net profit, ₹ lakh")
    ax.legend(frameon=False)
    _save(fig, out, "10_risk_return")
