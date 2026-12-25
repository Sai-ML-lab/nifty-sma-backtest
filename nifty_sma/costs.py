"""NIFTY futures and options charges, by date. Rates are fractions of traded value.

For options, traded value is the premium. STT is charged on the sell side only. Exchange fees include
the investor-protection levy; rates before October 2024 are approximate, by a few hundredths of a point.
"""
from __future__ import annotations

from datetime import date

FUTURES = {
    "stt_sell": [(date(2000, 1, 1), 0.0001), (date(2023, 4, 1), 0.000125),
                 (date(2024, 10, 1), 0.0002), (date(2026, 4, 1), 0.0005)],
    "exchange": [(date(2000, 1, 1), 0.00002), (date(2024, 10, 1), 0.0000183)],
    "stamp_buy": 0.00002,
}
OPTIONS = {
    "stt_sell": [(date(2000, 1, 1), 0.0005), (date(2023, 4, 1), 0.000625),
                 (date(2024, 10, 1), 0.001), (date(2026, 4, 1), 0.0015)],
    "exchange": [(date(2000, 1, 1), 0.00053), (date(2023, 4, 1), 0.0005), (date(2024, 10, 1), 0.0003553)],
    "stamp_buy": 0.00003,
}
SEBI = 0.000001
GST = 0.18


def rate(table: list, on: date) -> float:
    current = table[0][1]
    for start, value in table:
        if on >= start:
            current = value
    return current


class CostModel:
    def __init__(self, enabled: bool = True, brokerage_per_order: float = 20.0, rates: dict = OPTIONS):
        self.rates = rates
        self.enabled = enabled
        self.brokerage = brokerage_per_order

    def order(self, side: int, price: float, qty: float, on: date) -> tuple[float, float]:
        """Return (brokerage, statutory and exchange charges) for one order. side: +1 buy, -1 sell."""
        if not self.enabled:
            return 0.0, 0.0
        value = price * qty
        exchange, sebi = value * rate(self.rates["exchange"], on), value * SEBI
        gst = GST * (self.brokerage + exchange + sebi)
        tax = value * (self.rates["stamp_buy"] if side > 0 else rate(self.rates["stt_sell"], on))
        return self.brokerage, exchange + sebi + gst + tax
