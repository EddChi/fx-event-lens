"""Future release dates of the tracked events, for This Week when its calendar is empty.

The free Forex Factory feed stops at the end of the current week. FRED (US) and the ONS (UK)
publish their release calendars further ahead, so `fxlens update` stores the next HORIZON of
them (spec section 29). Central bank dates are already in the seeds. Each event's dates are
replaced on every run, so a release that is moved or cancelled does not linger.
"""

from datetime import datetime, timedelta

from sqlalchemy import Engine, delete, insert, select
from sqlalchemy.orm import Session

from fxlens.db.models import EventDefinition, ScheduledRelease
from fxlens.domain.timeutil import local_to_utc
from fxlens.sources.fred import SOURCE as FRED
from fxlens.sources.fred import FredClient, parse_release_dates
from fxlens.sources.ons import ONS_EVENTS, OnsClient, parse_releases
from fxlens.sources.ons import SOURCE as ONS

HORIZON = timedelta(days=60)


def _store(
    engine: Engine, code: str, times: set[datetime], source: str, now: datetime, until: datetime
) -> int:
    rows = [
        {"event_code": code, "release_at_utc": t, "source": source, "fetched_at": now}
        for t in sorted(times)
        if now < t <= until
    ]
    with engine.begin() as conn:
        conn.execute(delete(ScheduledRelease).where(ScheduledRelease.event_code == code))
        if rows:
            conn.execute(insert(ScheduledRelease), rows)
    return len(rows)


def ingest_schedule(
    engine: Engine, fred: FredClient | None, ons: OnsClient | None, now: datetime
) -> dict[str, int]:
    """Replace the stored future dates. Returns how many each event has."""
    until = now + HORIZON
    with Session(engine, expire_on_commit=False) as session:
        definitions = {d.code: d for d in session.scalars(select(EventDefinition))}
    counts = {}
    if fred is not None:
        for code, d in sorted(definitions.items()):
            if d.fred_release_id is None:
                continue
            days = parse_release_dates(fred.scheduled_dates(d.fred_release_id, now.date()))
            times = {local_to_utc(day, d.release_time_local, d.release_tz) for day in days}
            counts[code] = _store(engine, code, times, FRED, now, until)
    if ons is not None:
        for code, event in ONS_EVENTS.items():
            if code not in definitions:
                continue
            found = ons.releases(event.query, now.date(), until.date(), upcoming=True)
            times = {r.at_utc for r in parse_releases(found, event)}
            counts[code] = _store(engine, code, times, ONS, now, until)
    return counts
