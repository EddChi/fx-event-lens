"""Upcoming events: the latest Forex Factory snapshot (with forecast and previous), plus
seeded central bank dates the snapshot does not cover. Used by the This Week API and by
`fxlens alerts`, so both show the same list.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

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


def scheduled_events(
    conn: Connection | Session,
    start: datetime,
    end: datetime,
    currencies: set[str],
    impacts: set[str],
) -> list[Upcoming]:
    """Tracked events with a known date in start <= t < end: official release calendars
    (ingest_schedule) and seeded central bank dates. No forecasts. For looking ahead only:
    the alerts use upcoming_events."""
    chosen = (EventDefinition.currency.in_(currencies), EventDefinition.impact.in_(impacts))
    found: dict[tuple[str, datetime], Upcoming] = {}
    for table in (ScheduledRelease, EventOccurrence):
        rows = conn.execute(
            select(
                table.event_code,
                table.release_at_utc,
                table.source,
                EventDefinition.name,
                EventDefinition.currency,
                EventDefinition.impact,
            )
            .join(EventDefinition, EventDefinition.code == table.event_code)
            .where(table.release_at_utc >= start, table.release_at_utc < end, *chosen)
        )
        for r in rows:
            at = _utc(r.release_at_utc)
            found[(r.event_code, at)] = Upcoming(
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
    return sorted(found.values(), key=lambda u: (u.release_at_utc, u.currency, u.title))
