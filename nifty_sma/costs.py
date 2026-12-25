"""NIFTY futures transaction charges, by date. Rates are fractions of traded value.

STT (sell side): 0.01% to Mar 2023, 0.0125% from 1 Apr 2023, 0.02% from 1 Oct 2024,
0.05% from 1 Apr 2026. Exchange fee includes the investor-protection levy; the rate before
October 2024 is approximate, and the difference is well under a point per round trip.
"""
from __future__ import annotations

from datetime import date

STT_SELL = [(date(2000, 1, 1), 0.0001), (date(2023, 4, 1), 0.000125),
            (date(2024, 10, 1), 0.0002), (date(2026, 4, 1), 0.0005)]
EXCHANGE = [(date(2000, 1, 1), 0.00002), (date(2024, 10, 1), 0.0000183)]
SEBI = 0.000001
STAMP_BUY = 0.00002
GST = 0.18


def rate(table: list, on: date) -> float:
    current = table[0][1]
    for start, value in table:
        if on >= start:
            current = value
    return current


class CostModel:
    def __init__(self, enabled: bool = True, brokerage_per_order: float = 20.0):
        self.enabled = enabled
        self.brokerage = brokerage_per_order

    def order(self, side: int, price: float, qty: float, on: date) -> tuple[float, float]:
        """Return (brokerage, statutory and exchange charges) for one order. side: +1 buy, -1 sell."""
        if not self.enabled:
            return 0.0, 0.0
        value = price * qty
        exchange, sebi = value * rate(EXCHANGE, on), value * SEBI
        gst = GST * (self.brokerage + exchange + sebi)
        tax = value * (STAMP_BUY if side > 0 else rate(STT_SELL, on))
        return self.brokerage, exchange + sebi + gst + tax
