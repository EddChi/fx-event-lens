"""Does a surprise move the pair, and does the move carry on? Pure functions, no I/O.

The surprise is the published figure minus the forecast. Every event studied is one where
a higher figure is expected to help the dollar, so a positive surprise should push GBP/USD
or EUR/USD down. All moves here are turned round so that a plus means "the way the
surprise pointed".

The groups and the exits were chosen on 27 Dec 2026, before any result was seen. Adding
more until one looks good would find luck, not an edge.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from statistics import correlation, median

from fxlens.domain.backtest import Summary, Trade, summarise

EXITS = (15, 60)  # minutes after the release; the entry is always 1 minute after it


@dataclass(frozen=True)
class Case:
    release_at: datetime
    surprise: Decimal
    pips_t1: Decimal | None  # the pair's own move, not turned round
    pips_t60: Decimal | None
    trades: dict[int, Trade]  # by exit: the dollar's side of the surprise, after the spread


@dataclass(frozen=True)
class Group:
    name: str
    releases: int
    right_t1: tuple[int, int]  # moves the surprise's way, out of moves that were not zero
    right_t60: tuple[int, int]
    trades: dict[int, Summary]


@dataclass(frozen=True)
class Study:
    releases: int
    no_surprise: int  # came in exactly as forecast, left out of the groups
    big: Decimal | None  # the smallest surprise that counts as one of the larger half
    corr_t1: float | None  # size and sign of surprise against the turned round move
    corr_t60: float | None
    groups: list[Group]


def _right(cases: Sequence[Case], attr: str) -> tuple[int, int]:
    moves = [(c.surprise, getattr(c, attr)) for c in cases]
    moved = [(s, m) for s, m in moves if m is not None and m != 0]
    return sum(1 for s, m in moved if (s > 0) == (m < 0)), len(moved)


def _corr(cases: Sequence[Case], attr: str) -> float | None:
    pairs = [(float(c.surprise), -float(m)) for c in cases if (m := getattr(c, attr)) is not None]
    if len(pairs) < 3 or any(len(set(side)) < 2 for side in zip(*pairs, strict=True)):
        return None
    return round(correlation(*zip(*pairs, strict=True)), 2)


def _group(name: str, cases: Sequence[Case]) -> Group:
    trades = {x: summarise([c.trades[x] for c in cases]) for x in EXITS}
    return Group(name, len(cases), _right(cases, "pips_t1"), _right(cases, "pips_t60"), trades)


def study(cases: Sequence[Case]) -> Study:
    ordered = sorted(cases, key=lambda c: c.release_at)
    surprised = [c for c in ordered if c.surprise != 0]
    big = median([abs(c.surprise) for c in surprised]) if surprised else None
    half = len(surprised) // 2
    groups = [
        _group("Every surprise", surprised),
        _group("Larger half of the surprises", [c for c in surprised if abs(c.surprise) >= big]),
        _group("Older half of the releases", surprised[:half]),
        _group("Newer half of the releases", surprised[half:]),
    ]
    return Study(
        releases=len(ordered),
        no_surprise=len(ordered) - len(surprised),
        big=big,
        corr_t1=_corr(ordered, "pips_t1"),
        corr_t60=_corr(ordered, "pips_t60"),
        groups=groups if surprised else [],
    )
