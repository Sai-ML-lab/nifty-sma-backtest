"""Risk rules. Each is independent, and each only answers questions: the engine places orders.

All prices handled here are "favourable points": the position's gain in points since entry, so a
long and a short use the same arithmetic.
"""
from __future__ import annotations


class TradeLoss:
    """Exit when the open loss on one trade reaches pct of capital."""

    reason = "trade_loss"

    def __init__(self, cfg: dict, capital: float, qty: float):
        self.cadence = cfg["cadence"] if cfg["enabled"] else None
        self.level = -cfg["pct"] * capital / qty


class DailyLoss:
    """Exit and stop for the day when net P&L (realised + open - charges) reaches -pct of capital."""

    reason = "daily_loss"

    def __init__(self, cfg: dict, capital: float, qty: float):
        self.cadence = cfg["cadence"] if cfg["enabled"] else None
        self.limit = cfg["pct"] * capital
        self.qty = qty

    def level(self, realised_net: float, open_trade_charges: float) -> float:
        """Points on the open trade at which the day's net P&L reaches the limit."""
        return (open_trade_charges - realised_net - self.limit) / self.qty

    def breached(self, realised_net: float) -> bool:
        return self.cadence is not None and realised_net <= -self.limit


class TrailingStop:
    """Stop that activates at +activation, locks +lock, then follows the best price by distance."""

    reason = "trailing_stop"

    def __init__(self, cfg: dict):
        on = cfg["enabled"]
        self.update_cadence = cfg["update_cadence"] if on else None
        self.trigger_cadence = cfg["trigger_cadence"] if on else None
        self.activation = cfg["activation"]
        self.lock = cfg["lock"]
        self.distance = cfg["distance"]
        self.reset()

    def reset(self) -> None:
        self.level: float | None = None

    def update(self, points: float) -> None:
        """Move the stop for an observed gain. The level never moves backwards."""
        if points < self.activation:
            return
        new = max(self.lock, points - self.distance)
        if self.level is None or new > self.level:
            self.level = new
