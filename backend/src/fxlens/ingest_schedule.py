"""Future release dates of the tracked events, for This Week when its calendar is empty.

The free Forex Factory feed stops at the end of the current week. FRED (US) and the ONS (UK)
publish their release calendars further ahead, so `fxlens update` stores the next HORIZON of
them (spec section 29). FRED adds a new year late (on 24 Dec 2026 it had nothing for 2027), so
seeds/us_release_dates.csv holds the official US dates and is used past the last date FRED has.
Central bank, ISM and consumer survey dates are already in the seeds. Each event's dates are
replaced on every run, so a release that is moved or cancelled does not linger.
"""

import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, delete, insert, select
from sqlalchemy.orm import Session

from fxlens.db.models import EventDefinition, ScheduledRelease
from fxlens.domain.timeutil import local_to_utc
from fxlens.sources.fred import SOURCE as FRED
from fxlens.sources.fred import FredClient, parse_release_dates
from fxlens.sources.ons import ONS_EVENTS, OnsClient, parse_releases
from fxlens.sources.ons import SOURCE as ONS

HORIZON = timedelta(days=60)
US_DATES_FILE = "us_release_dates.csv"


def read_us_dates(seeds_dir: Path) -> dict[str, list[date]]:
    """Release days by event code, from the hand-written seed file."""
    out: dict[str, list[date]] = {}
    with (seeds_dir / US_DATES_FILE).open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["event_code"], []).append(date.fromisoformat(r["date"]))
    return out


def _store(
    engine: Engine, code: str, times: dict[datetime, str], now: datetime, until: datetime
) -> int:
    """Replace the event's rows. `times` maps each release time to its source."""
    rows = [
        {"event_code": code, "release_at_utc": t, "source": source, "fetched_at": now}
        for t, source in sorted(times.items())
        if now < t <= until
    ]
    with engine.begin() as conn:
        conn.execute(delete(ScheduledRelease).where(ScheduledRelease.event_code == code))
        if rows:
            conn.execute(insert(ScheduledRelease), rows)
    return len(rows)


def ingest_schedule(
    engine: Engine,
    fred: FredClient | None,
    ons: OnsClient | None,
    now: datetime,
    seeds_dir: Path,
) -> dict[str, int]:
    """Replace the stored future dates. Returns how many each event has."""
    until = now + HORIZON
    with Session(engine, expire_on_commit=False) as session:
        definitions = {d.code: d for d in session.scalars(select(EventDefinition))}
    seeded = read_us_dates(seeds_dir)
    counts = {}
    for code, d in sorted(definitions.items()):
        if d.fred_release_id is None:
            continue
        days: dict[date, str] = {}
        if fred is not None:
            found = fred.scheduled_dates(d.fred_release_id, now.date())
            days = dict.fromkeys(parse_release_dates(found), FRED)
        last = max(days, default=date.min)
        days |= {day: f"seed:{US_DATES_FILE}" for day in seeded.get(code, []) if day > last}
        times = {
            local_to_utc(day, d.release_time_local, d.release_tz): source
            for day, source in days.items()
        }
        counts[code] = _store(engine, code, times, now, until)
    if ons is not None:
        for code, event in ONS_EVENTS.items():
            if code not in definitions:
                continue
            found = ons.releases(event.query, now.date(), until.date(), upcoming=True)
            times = {r.at_utc: ONS for r in parse_releases(found, event)}
            counts[code] = _store(engine, code, times, now, until)
    return counts
