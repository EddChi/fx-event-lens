"""Turn raw FRED levels into the headline figure traders quote.

Each US event in seeds/event_definitions.csv names one transform in `value_transform`.
"""

from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal


def _round(value: Decimal, places: str) -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def pct_change(current: Decimal, prior: Decimal) -> Decimal:
    """Month-on-month % change, e.g. CPI 0.3. Rounded to 2 dp (the release rounds to 1)."""
    return _round((current / prior - 1) * 100, "0.01")


def diff(current: Decimal, prior: Decimal) -> Decimal:
    """Change in level, e.g. payrolls in thousands of jobs."""
    return current - prior


def annualised_pct_change(current: Decimal, prior: Decimal) -> Decimal:
    """Quarter-on-quarter change at an annual rate, the GDP headline. Rounded to 2 dp."""
    ratio = float(current / prior)
    return _round(Decimal(str((ratio**4 - 1) * 100)), "0.01")


TRANSFORMS: dict[str, tuple[Callable[[Decimal, Decimal], Decimal], str]] = {
    "pct_change": (pct_change, "% m/m"),
    "diff": (diff, "change"),
    "annualised_pct_change": (annualised_pct_change, "% q/q annualised"),
}
