"""Whipsaw analysis. It looks at prices after an exit, so it is for reporting only."""
from __future__ import annotations

import pandas as pd

WINDOWS = (15, 30, 60)


def trailing(trades: pd.DataFrame, sessions: list, end_minute: int = 360, reentry_cost: float = 0.0) -> pd.DataFrame:
    """One row per trailing-stop exit, with what the market did next (up to the square-off time).

    A whipsaw is an exit after which price went beyond the trade's best price within the window:
    the original move resumed and the trade would have made a new high. Prices are those of the
    instrument that was traded, so for options they are premiums.
    """
    by_date = {s.date: s for s in sessions}
    rows = []
    for t in trades[trades.exit_reason == "trailing_stop"].itertuples():
        s = by_date[t.date]
        _, high, low, close, _ = s.candles(t.kind, t.strike)
        row = {"date": t.date, "side": t.side, "exit_minute": t.exit_minute, "exit_price": t.exit_price}
        for w in WINDOWS:
            stop = min(t.exit_minute + w, end_minute)
            hi, lo = high[t.exit_minute:stop], low[t.exit_minute:stop]
            if not hi:
                hi = lo = [t.exit_price]
            up, down = max(hi) - t.exit_price, min(lo) - t.exit_price
            fav, adv = (up, down) if t.direction > 0 else (-down, -up)
            last = close[stop - 1] if stop > t.exit_minute else t.exit_price
            row[f"mfe_{w}"], row[f"mae_{w}"] = max(fav, 0.0), min(adv, 0.0)
            row[f"whipsaw_{w}"] = t.points + fav > t.mfe
            row[f"reentry_profitable_{w}"] = t.direction * (last - t.exit_price) > reentry_cost
        rows.append(row)
    return pd.DataFrame(rows)


def flips(trades: pd.DataFrame) -> dict:
    """Runs of two or more losing trades in one day, each closed by an SMA flip."""
    flip = trades.exit_reason == "sma_flip"
    losing = flip & (trades.net <= 0)
    group = (~losing).cumsum().astype(str) + trades.date.astype(str)
    runs = losing.groupby(group).transform("sum")
    whip = losing & (runs >= 2)
    return {
        "reversals": int(flip.sum()), "losing_reversals": int(losing.sum()),
        "avg_net_per_reversal": float(trades.net[flip].mean()) if flip.any() else 0.0,
        "longest_losing_run": int(runs.max()) if len(runs) else 0,
        "whipsaw_trades": int(whip.sum()), "whipsaw_loss": float(trades.net[whip].sum()),
        "reversal_costs": float(trades.costs[flip].sum()),
    }


def summarise(trades: pd.DataFrame, sessions: list, reentry_cost: float) -> dict:
    out = {f"flip_{k}": v for k, v in flips(trades).items()}
    tr = trailing(trades, sessions, reentry_cost=reentry_cost)
    out["trail_exits"] = len(tr)
    for w in WINDOWS:
        n = len(tr)
        out[f"trail_whipsaws_{w}"] = int(tr[f"whipsaw_{w}"].sum()) if n else 0
        out[f"trail_whipsaw_rate_{w}"] = float(tr[f"whipsaw_{w}"].mean()) if n else 0.0
        out[f"trail_reentry_profitable_{w}"] = float(tr[f"reentry_profitable_{w}"].mean()) if n else 0.0
        out[f"trail_missed_points_{w}"] = float(tr.loc[tr[f"whipsaw_{w}"], f"mfe_{w}"].sum()) if n else 0.0
    return out
