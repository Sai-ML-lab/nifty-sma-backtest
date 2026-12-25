"""Performance metrics from a trade log. Capital is fixed; profits are not reinvested."""
from __future__ import annotations

import numpy as np
import pandas as pd


def daily_net(trades: pd.DataFrame, dates: list) -> pd.Series:
    base = pd.Series(0.0, index=pd.DatetimeIndex(dates))
    if trades.empty:
        return base
    return base.add(trades.groupby("date").net.sum(), fill_value=0.0)


def equity_curve(trades: pd.DataFrame, dates: list, capital: float) -> pd.Series:
    return capital + daily_net(trades, dates).cumsum()


def drawdown(equity: pd.Series, capital: float) -> tuple[pd.Series, int]:
    """Drawdown in rupees from the running peak, and the longest spell below a peak in calendar days."""
    peak = equity.cummax().clip(lower=capital)
    dd = equity - peak
    longest, start = 0, equity.index[0]
    for d, below in (dd < 0).items():
        if below:
            longest = max(longest, (d - start).days)
        else:
            start = d
    return dd, longest


def _max_run(flags: np.ndarray) -> int:
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def summarise(trades: pd.DataFrame, dates: list, capital: float) -> dict:
    day = daily_net(trades, dates)
    eq = capital + day.cumsum()
    dd, dd_days = drawdown(eq, capital)
    years = ((day.index[-1] - day.index[0]).days + 1) / 365.25
    net, final = float(trades.net.sum()), float(eq.iloc[-1])
    win, loss = trades[trades.net > 0], trades[trades.net <= 0]
    gross_day = (trades.gross_points).groupby(trades.date).sum().reindex(day.index, fill_value=0.0)
    maxdd = float(-dd.min())
    prot = trades[trades.exit_reason.isin(["trade_loss", "trailing_stop", "daily_loss"])]
    reached = prot.points + _exit_slip(prot)
    trail = trades[trades.trail_active]
    return {
        "initial_capital": capital, "final_capital": final, "net_profit": net,
        "simple_annual_return": net / capital / years,
        "cagr": (final / capital) ** (1 / years) - 1 if final > 0 else None,
        "max_drawdown": maxdd, "max_drawdown_pct_of_capital": maxdd / capital,
        "drawdown_days": dd_days, "worst_day": float(day.min()),
        "recovery_factor": net / maxdd if maxdd else None,
        "daily_sharpe": float(day.mean() / day.std() * np.sqrt(250)) if day.std() else None,
        "trades": len(trades), "wins": len(win), "losses": len(loss), "win_rate": len(win) / len(trades),
        "avg_win": float(win.net.mean()) if len(win) else 0.0,
        "avg_loss": float(loss.net.mean()) if len(loss) else 0.0,
        "worst_trade": float(trades.net.min()),
        "profit_factor": float(win.net.sum() / -loss.net.sum()) if loss.net.sum() else None,
        "expectancy": float(trades.net.mean()),
        "max_consecutive_losses": _max_run((trades.net <= 0).to_numpy()),
        "avg_holding_minutes": float(trades.holding_minutes.mean()),
        "gross_points": float(trades.gross_points.sum()),
        "gross_points_per_day": float(gross_day.mean()),
        "gross_points_t_stat": float(gross_day.mean() / gross_day.std() * np.sqrt(len(gross_day))),
        "net_points": net / float(trades.qty.iloc[0]),
        "brokerage": float(trades.brokerage.sum()), "statutory_and_exchange": float(trades.charges.sum()),
        "slippage": float((trades.slippage_points * trades.qty).sum()), "total_costs": float(trades.costs.sum()),
        "avg_stop_overshoot_points": float((prot.exit_level.astype(float) - reached).mean()) if len(prot) else 0.0,
        "stale_exits": int(trades.stale_exit.sum()),
        "avg_giveback_points": float((trail.mfe - trail.points).mean()) if len(trail) else 0.0,
        **{f"exits_{r}": int((trades.exit_reason == r).sum())
           for r in ("trade_loss", "trailing_stop", "daily_loss", "sma_flip", "day_end")},
    }


def _exit_slip(trades: pd.DataFrame) -> pd.Series:
    """Entry and exit slippage are the same setting, so half of a trade's slippage belongs to the exit."""
    return trades.slippage_points / 2


def monthly_returns(trades: pd.DataFrame, dates: list, capital: float) -> pd.DataFrame:
    m = daily_net(trades, dates) / capital
    return m.groupby([m.index.year, m.index.month]).sum().unstack()


def yearly_net(trades: pd.DataFrame, dates: list) -> pd.Series:
    d = daily_net(trades, dates)
    return d.groupby(d.index.year).sum()
