"""Releases that came out in the same minute as another tracked event. The price move after them
belongs to both, so the site says so."""

from datetime import UTC, datetime

from sqlalchemy import and_, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, aliased

from fxlens.db.models import EventDefinition, EventOccurrence


def shared_minutes(conn: Connection | Session, code: str) -> dict[datetime, list[str]]:
    """The names of the other events by release time, for the times `code` shares."""
    other = aliased(EventOccurrence)
    rows = conn.execute(
        select(EventOccurrence.release_at_utc, EventDefinition.name)
        .join(
            other,
            and_(
                other.release_at_utc == EventOccurrence.release_at_utc,
                other.event_code != EventOccurrence.event_code,
            ),
        )
        .join(EventDefinition, EventDefinition.code == other.event_code)
        .where(EventOccurrence.event_code == code)
        .order_by(EventOccurrence.release_at_utc, EventDefinition.name)
    )
    out: dict[datetime, list[str]] = {}
    for at, name in rows:
        at = at if at.tzinfo else at.replace(tzinfo=UTC)  # SQLite drops the zone
        out.setdefault(at, []).append(name)
    return out
