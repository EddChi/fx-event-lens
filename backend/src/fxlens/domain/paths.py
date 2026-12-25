"""The price path around a release, minute by minute (spec section 31). Pure, no I/O.

Same prices as the reaction metrics: minute m is P(T + m) minus the baseline P(T), in pips,
so the values at 1, 5, 15 and 60 minutes equal pips_t1, pips_t5, pips_t15 and pips_t60.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal

from fxlens.domain.reactions import ONE_DP, PIP, Bar, price_at

PATH_MINUTES = range(-10, 61)


def move_path(bars: Sequence[Bar], t0: datetime, pip: Decimal = PIP) -> list[Decimal | None] | None:
    """One value per minute in PATH_MINUTES, None where the price is missing or stale.
    None instead of a list if there is no baseline price to measure from."""
    baseline = price_at(bars, t0)
    if baseline is None:
        return None
    prices = [price_at(bars, t0 + timedelta(minutes=m)) for m in PATH_MINUTES]
    return [None if p is None else ((p - baseline) / pip).quantize(ONE_DP) for p in prices]
