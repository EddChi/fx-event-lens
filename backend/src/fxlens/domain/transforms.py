"""Turn raw FRED levels into the headline figure traders quote.

Each US event in seeds/event_definitions.csv names one transform in `value_transform`.
"""

from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal


def _round(value: Decimal, places: str) -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def pct_change(current: Decimal, prior: Decimal) -> Decimal:
    """Month-on-month % change, e.g. CPI 0.2700. Kept to 4 dp, because rounding to 2
    and then to the 1 the agency publishes turns 0.4499 into 0.5."""
    return _round((current / prior - 1) * 100, "0.0001")


def diff(current: Decimal, prior: Decimal) -> Decimal:
    """Change in level, e.g. payrolls in thousands of jobs."""
    return current - prior


def diff_thousands(current: Decimal, prior: Decimal) -> Decimal:
    """Change in thousands, for a level that FRED gives in single persons (ADP)."""
    return (current - prior) / 1000


def level(current: Decimal, prior: Decimal) -> Decimal:
    """The figure itself, e.g. job openings in thousands. `prior` is not needed."""
    return current


def level_thousands(current: Decimal, prior: Decimal) -> Decimal:
    """The figure itself in thousands, for one FRED gives in single persons (jobless claims)."""
    return current / 1000


def annualised_pct_change(current: Decimal, prior: Decimal) -> Decimal:
    """Quarter-on-quarter change at an annual rate, the GDP headline. Kept to 4 dp."""
    ratio = float(current / prior)
    return _round(Decimal(str((ratio**4 - 1) * 100)), "0.0001")


TRANSFORMS: dict[str, tuple[Callable[[Decimal, Decimal], Decimal], str]] = {
    "pct_change": (pct_change, "% m/m"),
    "diff": (diff, "change"),
    "diff_thousands": (diff_thousands, "change"),
    "openings": (level, "openings"),
    "claims": (level_thousands, "claims"),
    "annualised_pct_change": (annualised_pct_change, "% q/q annualised"),
}

# Decimal places the agencies publish each figure with. FRED gives index levels, so our
# CPI m/m can be 0.27 where BLS publishes 0.3; comparing with a forecast uses the
# published figure.
PUBLISHED_PLACES: dict[str, int] = {
    "% m/m": 1,
    "change": 0,
    "% q/q annualised": 1,
    "% y/y": 1,  # UK CPI (ONS figures are already rounded as published)
    "%": 1,  # UK unemployment rate
    "index": 1,  # ISM and the consumer surveys
    "claims": 0,  # weekly jobless claims, in thousands: 214K
    "openings": -1,  # JOLTS, in thousands: calendars write 7.74M
}


def published(actual: Decimal | None, unit: str | None) -> Decimal | None:
    """The actual rounded the way the agency publishes it (unchanged for unknown units)."""
    if actual is None or unit not in PUBLISHED_PLACES:
        return actual
    return _round(actual, str(Decimal(1).scaleb(-PUBLISHED_PLACES[unit])))


def surprise(actual: Decimal | None, forecast: Decimal | None, unit: str | None) -> Decimal | None:
    """Published actual minus forecast, or None when either is missing."""
    shown = published(actual, unit)
    if shown is None or forecast is None:
        return None
    return shown - forecast
