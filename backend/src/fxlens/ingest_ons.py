"""`fxlens ingest ons`: past UK release times and figures from the ONS.

For each UK event (sources/ons.py ONS_EVENTS):
1. The release calendar gives each bulletin's exact release time and the month it covers.
2. The time series gives the figure for that month (actual) and the month before
   (previous).
3. A release is stored once. Its actual, once set, is never overwritten, so a release
   fetched on its release day (the scheduled update runs at 09:30) keeps the first
   published figure even if ONS revises it later. Releases loaded in a backfill get the
   figure as published at that time, which for GDP and retail sales can include
   revisions (spec section 21). An actual still missing (the series not yet updated) is
   filled on a later run.
"""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Engine, insert, select, update

from fxlens.db.models import EventDefinition, EventOccurrence
from fxlens.sources.ons import (
    ONS_EVENTS,
    SOURCE,
    OnsClient,
    add_months,
    parse_months,
    parse_releases,
)


@dataclass(frozen=True)
class OnsResult:
    releases: int  # bulletins found in the period
    added: int  # new releases stored
    filled: int  # stored releases whose actual was filled in this run
    total: int  # releases of the event in the database


def archive(raw_dir: Path, name: str, payload: dict) -> None:
    path = raw_dir / SOURCE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def ingest_ons(
    engine: Engine, client: OnsClient, event_code: str, since: date, until: date, raw_dir: Path
) -> OnsResult:
    event = ONS_EVENTS.get(event_code)
    if event is None:
        raise ValueError(f"{event_code} has no ONS source. Known: {', '.join(ONS_EVENTS)}")
    with engine.connect() as conn:
        known = conn.scalar(select(EventDefinition.code).where(EventDefinition.code == event_code))
        if known is None:
            raise ValueError(f"Unknown event {event_code!r}. Run `fxlens seed` first.")

    now = datetime.now(UTC)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    found = client.releases(event.query, since, until)
    archive(raw_dir, f"releases/{event_code}_{stamp}.json", found)
    series = client.series(event.series_uri)
    archive(raw_dir, f"series/{event_code}_{stamp}.json", series)

    releases = parse_releases(found, event)
    values = parse_months(series)
    added = filled = 0
    with engine.begin() as conn:
        for r in releases:
            actual = values.get(r.month)
            previous = values.get(add_months(r.month, -1))
            figures = {
                "actual": None if actual is None else Decimal(actual),
                "previous": None if previous is None else Decimal(previous),
                "unit": event.unit,
                "source": SOURCE,
                "fetched_at": now,
            }
            row = conn.execute(
                select(EventOccurrence.id, EventOccurrence.actual).where(
                    EventOccurrence.event_code == event_code,
                    EventOccurrence.release_at_utc == r.at_utc,
                )
            ).first()
            if row is None:
                conn.execute(
                    insert(EventOccurrence).values(
                        event_code=event_code, release_at_utc=r.at_utc, **figures
                    )
                )
                added += 1
            elif row.actual is None and actual is not None:
                conn.execute(
                    update(EventOccurrence).where(EventOccurrence.id == row.id).values(**figures)
                )
                filled += 1
        total = len(
            conn.execute(
                select(EventOccurrence.id).where(EventOccurrence.event_code == event_code)
            ).all()
        )
    return OnsResult(releases=len(releases), added=added, filled=filled, total=total)
