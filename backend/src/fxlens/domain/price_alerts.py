"""When a price alert goes off (spec section 38). Pure functions, no I/O.

Both kinds look at the high and low of every minute, not only the price at the moment of
the check. So a jump that is over within a minute is still seen, even by a check that runs
every 5 minutes. The message just comes after it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

Direction = Literal["up", "down", "either"]


@dataclass(frozen=True)
class PriceBar:
    ts: datetime  # start of the minute
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class Level:
    """The price reaches `price` from below (up) or above (down)."""

    direction: Direction
    price: Decimal

    def __post_init__(self) -> None:
        if self.direction not in ("up", "down"):
            raise ValueError("a level needs a direction, up or down")
        if self.price <= 0:
            raise ValueError("the price must be above 0")


@dataclass(frozen=True)
class Move:
    """The price moves `percent` or more within `minutes`."""

    direction: Direction
    percent: Decimal
    minutes: int

    def __post_init__(self) -> None:
        if self.direction not in ("up", "down", "either"):
            raise ValueError("direction must be up, down or either")
        if not 0 < self.percent < 100:
            raise ValueError("the move must be above 0% and below 100%")
        if self.minutes < 1:
            raise ValueError("the time must be at least 1 minute")


@dataclass(frozen=True)
class Hit:
    ts: datetime  # the minute it happened in
    price: Decimal  # the level, or the furthest price of that minute
    start: Decimal | None = None  # moves only: the price it moved from


def _level_hit(rule: Level, bars: Sequence[PriceBar]) -> Hit | None:
    for b in bars:
        if b.high >= rule.price if rule.direction == "up" else b.low <= rule.price:
            return Hit(b.ts, rule.price)
    return None


def _move_hit(rule: Move, bars: Sequence[PriceBar]) -> Hit | None:
    share = rule.percent / 100
    window = timedelta(minutes=rule.minutes)
    for i, b in enumerate(bars):
        # Inside one minute it is unknown whether the high or the low came first, so a move
        # starts from an earlier minute or from this minute's open.
        earlier = [p for p in bars[:i] if b.ts - p.ts <= window]
        low = min([b.open, *(p.low for p in earlier)])
        high = max([b.open, *(p.high for p in earlier)])
        if rule.direction != "down" and b.high >= low * (1 + share):
            return Hit(b.ts, b.high, low)
        if rule.direction != "up" and b.low <= high * (1 - share):
            return Hit(b.ts, b.low, high)
    return None


def first_hit(rule: Level | Move, bars: Sequence[PriceBar]) -> Hit | None:
    """The first minute that sets the alert off. `bars` are oldest first and hold only
    prices that count: after the alert was saved, and after its last message."""
    return _level_hit(rule, bars) if isinstance(rule, Level) else _move_hit(rule, bars)
