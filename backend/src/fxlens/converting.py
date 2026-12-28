"""The releases around now, for the "Converting today?" panel (spec section 36). Read-only."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from fxlens.db.models import CalendarSnapshot
from fxlens.sources.forexfactory import CalendarEvent, parse_events
from fxlens.upcoming import Upcoming, scheduled_events, upcoming_events

BACK = timedelta(hours=1)  # a release this recent can still be moving the price
AHEAD = timedelta(hours=24)
IMPACTS = {"high", "medium"}
NEW_YORK = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Converting:
    until: datetime
    calendar_until: datetime | None  # after this only the tracked events' dates are known
    events: list[Upcoming]


def calendar_end(events: Sequence[CalendarEvent]) -> datetime | None:
    """When the weekly calendar stops: the Saturday midnight in New York after its last event."""
    times = [e.at_utc for e in events if e.at_utc is not None]
    if not times:
        return None
    last = max(times).astimezone(NEW_YORK).date()
    sunday = last + timedelta(days=7 - last.isoweekday() % 7)
    return datetime.combine(sunday, time(), NEW_YORK).astimezone(UTC)


def releases_around(conn: Session, now: datetime, currencies: set[str]) -> Converting:
    """High and medium-impact releases from an hour ago to 24 hours ahead. The official dates
    fill in only past the end of the weekly calendar, which knows better up to there."""
    start, until = now - BACK, now + AHEAD
    latest = conn.scalar(
        select(CalendarSnapshot.raw_json).order_by(CalendarSnapshot.id.desc()).limit(1)
    )
    ends = calendar_end(parse_events(latest or []))
    events = upcoming_events(conn, start, until, currencies, IMPACTS)
    known = {(e.event_code, e.release_at_utc) for e in events}
    after = max(start, ends) if ends else start
    events += [
        e
        for e in scheduled_events(conn, after, until, currencies, IMPACTS)
        if (e.event_code, e.release_at_utc) not in known
    ]
    events.sort(key=lambda e: (e.release_at_utc, e.currency, e.title))
    return Converting(until=until, calendar_until=ends, events=events)
