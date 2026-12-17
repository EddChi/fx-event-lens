"""Did the first move after a release hold? Same rules as the Event History page
(frontend/src/stats.ts, spec section 17). Pure functions, no I/O."""

from decimal import Decimal
from typing import Literal

# A first move smaller than this, in pips, is no clear first move: it is about the spread at
# release time (4.6 pips at the 10 Dec 2026 US CPI release).
CLEAR_MOVE_PIPS = Decimal(5)

Outcome = Literal["kept", "gave-back", "reversed", "unclear"]

LABEL: dict[Outcome, str] = {
    "kept": "kept going",
    "gave-back": "gave some back",
    "reversed": "reversed",
    "unclear": "no clear first move",
}


def _sign(x: Decimal) -> int:
    return (x > 0) - (x < 0)


def follow_through(first: Decimal | None, later: Decimal | None) -> Outcome | None:
    """kept: same direction and at least as far; gave-back: same direction but smaller;
    reversed: back to or past the price before the release. None if a value is missing."""
    if first is None or later is None:
        return None
    if abs(first) < CLEAR_MOVE_PIPS:
        return "unclear"
    if _sign(later) != _sign(first):
        return "reversed"
    return "kept" if abs(later) >= abs(first) else "gave-back"
