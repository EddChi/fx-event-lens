"""Upcoming events: the latest Forex Factory snapshot (with forecast and previous), plus
seeded dates the snapshot does not cover. `fxlens alerts` uses `upcoming_events`. The
This Week API uses `coming_events`, the same list with the official dates further ahead.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from fxlens.db.models import (
    CalendarSnapshot,
    EventDefinition,
    EventOccurrence,
    ScheduledRelease,
)
from fxlens.domain.calendar import event_code_for
from fxlens.sources.forexfactory import parse_events


@dataclass(frozen=True)
class Upcoming:
    release_at_utc: datetime
    currency: str
    title: str
    impact: str  # high, medium, low or holiday
    forecast: str | None
    previous: str | None
    event_code: str | None  # set when we track this event, links to its history
    occurrence_id: int | None
    source: str  # forexfactory, seed, fred or ons


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def upcoming_events(
    conn: Connection | Session,
    start: datetime,
    end: datetime,
    currencies: set[str],
    impacts: set[str],
) -> list[Upcoming]:
    """Events with start <= release time < end, sorted by time, currency and title."""
    tracked = conn.execute(
        select(EventOccurrence.id, EventOccurrence.event_code, EventOccurrence.release_at_utc)
        .join(EventDefinition)
        .where(and_(EventOccurrence.release_at_utc >= start, EventOccurrence.release_at_utc < end))
    ).all()
    occ_ids = {(code, _utc(t)): occ_id for occ_id, code, t in tracked}

    out: list[Upcoming] = []
    latest = conn.scalar(
        select(CalendarSnapshot.raw_json).order_by(CalendarSnapshot.id.desc()).limit(1)
    )
    for e in parse_events(latest or []):
        if e.at_utc is None or not (start <= e.at_utc < end):
            continue
        if e.currency not in currencies or e.impact.lower() not in impacts:
            continue
        code = event_code_for(e.currency, e.title)
        out.append(
            Upcoming(
                release_at_utc=e.at_utc,
                currency=e.currency,
                title=e.title,
                impact=e.impact.lower(),
                forecast=e.forecast or None,
                previous=e.previous or None,
                event_code=code,
                occurrence_id=occ_ids.get((code, e.at_utc)),
                source="forexfactory",
            )
        )

    covered = {(u.event_code, u.release_at_utc) for u in out}
    definitions = {
        d.code: d
        for d in conn.execute(
            select(
                EventDefinition.code,
                EventDefinition.name,
                EventDefinition.currency,
                EventDefinition.impact,
            )
        )
    }
    for (code, t), occ_id in occ_ids.items():
        d = definitions[code]
        if (code, t) in covered or d.currency not in currencies or d.impact not in impacts:
            continue
        out.append(
            Upcoming(
                release_at_utc=t,
                currency=d.currency,
                title=d.name,
                impact=d.impact,
                forecast=None,
                previous=None,
                event_code=code,
                occurrence_id=occ_id,
                source="seed",
            )
        )
    return sorted(out, key=lambda u: (u.release_at_utc, u.currency, u.title))


# FRED's GDP dates cover all three estimates of a quarter, not only the advance one.
SCHEDULED_NAMES = {"US_GDP": "GDP"}


IMPACTS = {"high", "medium", "low", "holiday"}
# Two dates of one event closer than this are the same release, listed by two sources. The
# most frequent event is weekly.
SAME_RELEASE = timedelta(days=3)


def coming_events(
    conn: Connection | Session,
    start: datetime,
    end: datetime,
    currencies: set[str],
    impacts: set[str],
) -> list[Upcoming]:
    """`upcoming_events`, plus the dates from the official release calendars
    (ingest_schedule) for releases it does not have. Those have no forecasts. A release in
    the snapshot keeps the snapshot's time and impact, also when that leaves it out."""
    known = [
        (u.event_code, u.release_at_utc)
        for u in upcoming_events(
            conn, start - SAME_RELEASE, end + SAME_RELEASE, currencies, IMPACTS
        )
    ]
    out = upcoming_events(conn, start, end, currencies, impacts)
    rows = conn.execute(
        select(
            ScheduledRelease.event_code,
            ScheduledRelease.release_at_utc,
            ScheduledRelease.source,
            EventDefinition.name,
            EventDefinition.currency,
            EventDefinition.impact,
        )
        .join(EventDefinition, EventDefinition.code == ScheduledRelease.event_code)
        .where(
            ScheduledRelease.release_at_utc >= start,
            ScheduledRelease.release_at_utc < end,
            EventDefinition.currency.in_(currencies),
            EventDefinition.impact.in_(impacts),
        )
    )
    for r in rows:
        at = _utc(r.release_at_utc)
        if any(code == r.event_code and abs(t - at) < SAME_RELEASE for code, t in known):
            continue
        out.append(
            Upcoming(
                release_at_utc=at,
                currency=r.currency,
                title=SCHEDULED_NAMES.get(r.event_code, r.name),
                impact=r.impact,
                forecast=None,
                previous=None,
                event_code=r.event_code,
                occurrence_id=None,
                source=r.source.split(":")[0],
            )
        )
    return sorted(out, key=lambda u: (u.release_at_utc, u.currency, u.title))
