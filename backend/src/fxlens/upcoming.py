"""Upcoming events: the latest Forex Factory snapshot (with forecast and previous), plus
seeded central bank dates the snapshot does not cover. Used by the This Week API and by
`fxlens alerts`, so both show the same list.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from fxlens.db.models import CalendarSnapshot, EventDefinition, EventOccurrence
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
    source: str  # forexfactory or seed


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
