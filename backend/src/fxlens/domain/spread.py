"""How wide the bid/ask spread is around a release (spec section 22). Pure functions.

The spread at instant t is ask minus bid of the candle whose close is the last known
price at t (the same rule as the reaction metrics and the backtest: the newest M1 candle
stamped at or before t - 1 min, none if 5 minutes or more old). So the spread at T + 1
is the one at the close of the first minute after the release.

Only the bid and ask closes are stored, so this is the spread at the end of each minute.
In the seconds right after a release it is often much wider than any number here.

Per release:
- normal: the median spread at T - 29 to T - 5 minutes, before any widening ahead of the
  release.
- peak: the widest spread at T + 1 to T + 15, and the minute it was seen.
- back to normal: the first minute from T + 1 at which the spread is at most
  NORMAL_FACTOR times normal, if that happens by T + 60.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from statistics import median

from fxlens.domain.backtest import Quote, quote_at
from fxlens.domain.reactions import ONE_DP, PIP

PROFILE_MINUTES = range(-10, 31)  # shown on the chart, minutes from the release
NORMAL_MINUTES = range(-29, -4)  # T - 29 to T - 5
PEAK_MINUTES = range(1, 16)
BACK_WITHIN = 60
NORMAL_FACTOR = Decimal("1.25")


@dataclass(frozen=True)
class ReleaseSpread:
    release_at: datetime
    by_minute: dict[int, Decimal | None]  # PROFILE_MINUTES -> spread in pips
    normal: Decimal | None
    at_release: Decimal | None  # just before the release (the close of T - 1)
    peak: Decimal | None
    peak_minute: int | None
    back_to_normal: int | None  # minutes after the release, None if not by T + 60


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(ONE_DP)


def spread_at(quotes: Sequence[Quote], t: datetime, pip: Decimal = PIP) -> Decimal | None:
    q = quote_at(quotes, t)
    if q is None or q.bid is None or q.ask is None:
        return None
    return _quantize((q.ask - q.bid) / pip)


def release_spread(quotes: Sequence[Quote], t0: datetime) -> ReleaseSpread:
    def at(minute: int) -> Decimal | None:
        return spread_at(quotes, t0 + timedelta(minutes=minute))

    before = [s for s in (at(m) for m in NORMAL_MINUTES) if s is not None]
    normal = _quantize(median(before)) if before else None

    peak = peak_minute = None
    for m in PEAK_MINUTES:
        s = at(m)
        if s is not None and (peak is None or s > peak):
            peak, peak_minute = s, m

    back = None
    if normal is not None:
        limit = normal * NORMAL_FACTOR
        for m in range(1, BACK_WITHIN + 1):
            s = at(m)
            if s is not None and s <= limit:
                back = m
                break

    return ReleaseSpread(
        release_at=t0,
        by_minute={m: at(m) for m in PROFILE_MINUTES},
        normal=normal,
        at_release=at(0),
        peak=peak,
        peak_minute=peak_minute,
        back_to_normal=back,
    )


@dataclass(frozen=True)
class MinuteSummary:
    minute: int
    median: Decimal | None
    widest: Decimal | None
    releases: int  # releases with a spread at this minute


@dataclass(frozen=True)
class SpreadSummary:
    releases: int  # releases with a normal spread (enough data to judge)
    normal: Decimal | None  # median of the releases' normal spreads
    peak: Decimal | None  # median peak
    back_to_normal: Decimal | None  # median minutes, over releases that got back by T+60
    not_back: int  # releases still wide at T + 60
    minutes: list[MinuteSummary]


def _median(values: list[Decimal]) -> Decimal | None:
    return _quantize(Decimal(median(values))) if values else None


def summarise_spreads(spreads: Sequence[ReleaseSpread]) -> SpreadSummary:
    usable = [s for s in spreads if s.normal is not None]
    minutes = []
    for m in PROFILE_MINUTES:
        values = [s.by_minute[m] for s in usable if s.by_minute[m] is not None]
        minutes.append(
            MinuteSummary(m, _median(values), max(values) if values else None, len(values))
        )
    back = [Decimal(s.back_to_normal) for s in usable if s.back_to_normal is not None]
    return SpreadSummary(
        releases=len(usable),
        normal=_median([s.normal for s in usable if s.normal is not None]),
        peak=_median([s.peak for s in usable if s.peak is not None]),
        back_to_normal=_median(back),
        not_back=sum(1 for s in usable if s.back_to_normal is None),
        minutes=minutes,
    )
