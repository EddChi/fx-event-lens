"""What past releases say to expect from the next one, and how far to trust it. Pure
functions, no I/O (spec section 35).

The questions, the horizons and the rule for "holds" were fixed on 28 Dec 2026, before any
result was seen. With about 17 events and four questions, some answers will look good by
luck. So a pattern only "holds" if there are at least MIN_RELEASES releases, luck alone
would give it less than once in a hundred, and the older and the newer half of the releases
both show it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from math import ceil, comb, erfc, sqrt
from statistics import StatisticsError, correlation, median
from typing import Literal

from fxlens.domain.reactions import ONE_DP

MIN_RELEASES = 30
LUCK = 0.01  # the largest chance of being luck that still counts as "holds"
MOST = 0.8  # "8 in 10 releases moved less than this"

Verdict = Literal["holds", "luck", "few"]


@dataclass(frozen=True)
class Past:
    """One past release. Moves are in pips, plus when the event's own currency gained."""

    release_at: datetime
    surprise: Decimal | None  # published figure minus forecast, None without a forecast
    gain_t1: Decimal | None
    gain_t60: Decimal | None
    size_before: Decimal | None  # size of the move over the half hour before the release
    size_after: Decimal | None  # and over the half hour after it


@dataclass(frozen=True)
class Tally:
    """How often something happened, against the half of the time that luck would give."""

    hits: int
    of: int
    chance: float | None  # of a split at least this uneven by luck
    verdict: Verdict


@dataclass(frozen=True)
class Size:
    releases: int
    typical: Decimal  # half of the moves after 60 minutes were smaller
    most: Decimal  # 8 in 10 were no larger


@dataclass(frozen=True)
class Bigger:
    """The typical size of the move after the smaller and the larger surprises."""

    releases: int
    larger_from: Decimal  # the smallest surprise in the larger half, ignoring direction
    after_smaller: Decimal | None
    after_larger: Decimal | None
    link: float | None  # rank correlation of the two sizes: 0 none, 1 perfect
    chance: float | None
    verdict: Verdict


@dataclass(frozen=True)
class Surprises:
    beats_up_t1: tuple[int, int]  # the currency gained after a figure above forecast, out of
    misses_down_t1: tuple[int, int]
    right_t1: Tally  # the way the surprise pointed, beats and misses together
    right_t60: Tally
    bigger: Bigger | None


@dataclass(frozen=True)
class Expect:
    releases: int
    stands_out: Tally  # the half hour after moved more than the half hour before
    up_t60: Tally  # the event's currency gained
    surprises: Surprises | None  # None for an event without forecasts


def luck(hits: int, of: int) -> float | None:
    """Chance that `of` coin flips split at least as unevenly as this (two-sided)."""
    if of == 0:
        return None
    tail = sum(comb(of, k) for k in range(max(hits, of - hits), of + 1))
    return min(1.0, 2 * tail / 2**of)


def _verdict(releases: int, chance: float | None, both_halves: bool) -> Verdict:
    if releases < MIN_RELEASES or chance is None:
        return "few"
    return "holds" if chance < LUCK and both_halves else "luck"


def tally(flags: Sequence[bool]) -> Tally:
    """`flags` in time order, oldest first."""
    hits, of = sum(flags), len(flags)
    half = of // 2
    sides = {2 * sum(part) > len(part) for part in (flags[:half], flags[half:])}
    even = any(2 * sum(part) == len(part) for part in (flags[:half], flags[half:]))
    chance = luck(hits, of)
    return Tally(hits, of, chance, _verdict(of, chance, len(sides) == 1 and not even))


def size(moves: Sequence[Decimal]) -> Size | None:
    if not moves:
        return None
    ordered = sorted(abs(m) for m in moves)
    most = ordered[ceil(MOST * len(ordered)) - 1]
    return Size(len(ordered), Decimal(median(ordered)).quantize(ONE_DP), most)


def _ranks(values: Sequence[Decimal]) -> list[float]:
    """1 for the smallest. Equal values share the middle of their ranks."""
    places: dict[Decimal, list[int]] = {}
    for place, value in enumerate(sorted(values), 1):
        places.setdefault(value, []).append(place)
    return [sum(places[v]) / len(places[v]) for v in values]


def link(pairs: Sequence[tuple[Decimal, Decimal]]) -> float | None:
    """Spearman's rank correlation. By rank, so the huge figures of 2020 count once each."""
    if len(pairs) < 3:
        return None
    left, right = zip(*pairs, strict=True)
    try:
        return correlation(_ranks(left), _ranks(right))
    except StatisticsError:  # every value the same on one side
        return None


def bigger(pairs: Sequence[tuple[Decimal, Decimal]]) -> Bigger | None:
    """`pairs` of (size of surprise, size of move) in time order. A figure exactly as
    forecast is a surprise of zero."""
    if not any(s for s, _ in pairs):
        return None
    middle = median(s for s, _ in pairs)
    larger_from = min(s for s, _ in pairs if s > 0 and s >= middle)
    small = [m for s, m in pairs if s < larger_from]
    large = [m for s, m in pairs if s >= larger_from]
    r = link(pairs)
    # Normal approximation of the chance of a link this strong either way by luck.
    chance = None if r is None else erfc(abs(r) * sqrt(len(pairs) - 1) / sqrt(2))
    half = len(pairs) // 2
    halves = [link(pairs[:half]), link(pairs[half:])]
    same = r is not None and all(h is not None and h * r > 0 for h in halves)
    return Bigger(
        releases=len(pairs),
        larger_from=larger_from,
        after_smaller=Decimal(median(small)).quantize(ONE_DP) if small else None,
        after_larger=Decimal(median(large)).quantize(ONE_DP) if large else None,
        link=None if r is None else round(r, 2),
        chance=chance,
        verdict=_verdict(len(pairs), chance, same),
    )


def _surprises(past: Sequence[Past]) -> Surprises | None:
    known = [p for p in past if p.surprise is not None]
    if not known:
        return None

    def moved(attr: str) -> list[tuple[bool, bool]]:
        """(above forecast, currency gained) for each surprise that moved the pair."""
        rows = [(p.surprise, getattr(p, attr)) for p in known]
        return [(s > 0, g > 0) for s, g in rows if s and g]

    first = moved("gain_t1")
    beats = [up for beat, up in first if beat]
    misses = [not up for beat, up in first if not beat]
    sizes = [(abs(p.surprise), abs(p.gain_t60)) for p in known if p.gain_t60 is not None]
    return Surprises(
        beats_up_t1=(sum(beats), len(beats)),
        misses_down_t1=(sum(misses), len(misses)),
        right_t1=tally([beat == up for beat, up in first]),
        right_t60=tally([beat == up for beat, up in moved("gain_t60")]),
        bigger=bigger(sizes),
    )


def expect(past: Sequence[Past]) -> Expect:
    ordered = sorted(past, key=lambda p: p.release_at)
    around = [(p.size_before, p.size_after) for p in ordered]
    return Expect(
        releases=len(ordered),
        stands_out=tally([a > b for b, a in around if a is not None and b is not None and a != b]),
        up_t60=tally([p.gain_t60 > 0 for p in ordered if p.gain_t60]),
        surprises=_surprises(ordered),
    )
