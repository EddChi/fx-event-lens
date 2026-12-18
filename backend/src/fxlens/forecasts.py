"""`fxlens compute forecasts`: copy forecasts from the stored Forex Factory snapshots onto
our releases (event_occurrences.forecast).

The free feed only lists the current week, so a release can only get a forecast if a
snapshot was stored in the week before it. History therefore starts with the first
snapshot (14 Dec 2026 on the first machine) and grows each week (spec section 20).

For each event, one calendar line is its headline (domain/calendar.py HEADLINE_TITLES).
The forecast used is the one in the newest snapshot fetched before the release time, so
a forecast changed during the week is taken at its last value before the release, and
snapshots fetched afterwards are ignored. A forecast for a release we have no row for
yet (FRED adds US releases after they happen) is applied on a later run. Every run
replays all snapshots, so running it twice gives the same result.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Engine, select, update

from fxlens.db.models import CalendarSnapshot, EventOccurrence
from fxlens.domain.calendar import headline_code, parse_figure
from fxlens.sources.forexfactory import parse_events


@dataclass(frozen=True)
class ForecastResult:
    found: int  # releases with a forecast in some snapshot
    updated: int  # rows whose forecast changed in this run
    no_release: int  # forecasts for releases not stored yet


def latest_forecasts(engine: Engine) -> dict[tuple[str, datetime], Decimal]:
    """(event code, release time) -> the forecast from the newest snapshot before it."""
    found: dict[tuple[str, datetime], Decimal] = {}
    with engine.connect() as conn:
        snapshots = conn.execute(
            select(CalendarSnapshot.fetched_at, CalendarSnapshot.raw_json).order_by(
                CalendarSnapshot.fetched_at
            )
        ).all()
    for fetched_at, payload in snapshots:
        if fetched_at.tzinfo is None:  # SQLite returns naive UTC times
            fetched_at = fetched_at.replace(tzinfo=UTC)
        for e in parse_events(payload if isinstance(payload, list) else []):
            code = headline_code(e.currency, e.title)
            figure = parse_figure(e.forecast)
            if code is None or figure is None or e.at_utc is None or fetched_at >= e.at_utc:
                continue
            found[(code, e.at_utc)] = figure  # oldest first, so newer snapshots win
    return found


def compute_forecasts(engine: Engine) -> ForecastResult:
    found = latest_forecasts(engine)
    updated = no_release = 0
    with engine.begin() as conn:
        for (code, at), figure in sorted(found.items()):
            row = conn.execute(
                select(EventOccurrence.id, EventOccurrence.forecast).where(
                    EventOccurrence.event_code == code, EventOccurrence.release_at_utc == at
                )
            ).first()
            if row is None:
                no_release += 1
            elif row.forecast is None or Decimal(row.forecast) != figure:
                conn.execute(
                    update(EventOccurrence)
                    .where(EventOccurrence.id == row.id)
                    .values(forecast=figure)
                )
                updated += 1
    return ForecastResult(found=len(found), updated=updated, no_release=no_release)
