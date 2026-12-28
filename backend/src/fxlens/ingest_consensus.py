"""`fxlens ingest consensus`: fill in past forecasts of US releases from Finance Calendar.

Only releases already stored, at exactly the same time, get a forecast, and one that is
there already (from the Forex Factory snapshots) is kept. Releases that come out at another
time than we stored are counted and left empty, since their prices are around the wrong
minute. Our own actuals stay as they are: theirs are only compared, as a check. The
surveys (ISM, Michigan, Conference Board) have no free source, so their empty actuals are
filled from here too.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select, update

from fxlens.db.models import EventOccurrence
from fxlens.domain.transforms import published
from fxlens.sources.financecalendar import (
    CONSENSUS_SERIES,
    SOURCE,
    FinanceCalendarClient,
    parse_page,
)

NEW_YORK = ZoneInfo("America/New_York")
PREVIOUS_WITHIN = timedelta(days=45)  # the release before it, not one after a gap


@dataclass
class ConsensusResult:
    received: int = 0  # releases in the answer
    first: date | None = None  # the oldest and newest of them
    last: date | None = None
    filled: int = 0
    kept: int = 0  # had a forecast already
    kept_different: list[str] = field(default_factory=list)  # and it is not the same
    other_time: list[str] = field(default_factory=list)  # same day, another time
    not_stored: int = 0
    actuals: int = 0  # results filled in, only for a series with keep_actual
    compared: int = 0  # both have an actual
    other_actual: list[str] = field(default_factory=list)


def ingest_consensus(
    engine: Engine, client: FinanceCalendarClient, event_code: str, raw_dir: Path
) -> ConsensusResult:
    series = CONSENSUS_SERIES.get(event_code)
    if series is None:
        raise ValueError(f"No past forecasts for {event_code!r}: {', '.join(CONSENSUS_SERIES)}.")
    rows = []
    folder = raw_dir / SOURCE
    folder.mkdir(parents=True, exist_ok=True)
    for n, page in enumerate(client.consensus_pages(series.code), start=1):
        (folder / f"{series.code}_{n}.json").write_text(json.dumps(page), encoding="utf-8")
        rows += parse_page(page, series)

    rows.sort(key=lambda r: r.release_at_utc)
    out = ConsensusResult(received=len(rows))
    if rows:
        days = [r.release_at_utc.astimezone(NEW_YORK).date() for r in rows]
        out.first, out.last = min(days), max(days)
    with engine.begin() as conn:
        stored = {}
        for occ in conn.execute(
            select(EventOccurrence).where(EventOccurrence.event_code == event_code)
        ).mappings():
            at = occ["release_at_utc"]
            at = at if at.tzinfo else at.replace(tzinfo=UTC)  # SQLite drops the zone
            stored[at.astimezone(NEW_YORK).date()] = (at, occ)
        for before, r in zip([None, *rows], rows, strict=False):
            day = r.release_at_utc.astimezone(NEW_YORK).date()
            if day not in stored:
                out.not_stored += 1
                continue
            at, occ = stored[day]
            if at != r.release_at_utc:
                out.other_time.append(f"{day} {_clock(r.release_at_utc)}, stored {_clock(at)}")
                continue
            ours = published(occ["actual"], occ["unit"])
            if ours is not None and r.actual is not None:
                out.compared += 1
                theirs = published(r.actual, occ["unit"])
                if ours != theirs:
                    out.other_actual.append(f"{day} {theirs:f}, stored {ours:f}")
            if series.keep_actual and occ["actual"] is None and r.actual is not None:
                near = before and r.release_at_utc - before.release_at_utc < PREVIOUS_WITHIN
                conn.execute(
                    update(EventOccurrence)
                    .where(EventOccurrence.id == occ["id"])
                    .values(
                        actual=r.actual, previous=before.actual if near else None, unit=series.unit
                    )
                )
                out.actuals += 1
            if r.consensus is None:
                continue
            if occ["forecast"] is not None:
                out.kept += 1
                if occ["forecast"] != r.consensus:
                    out.kept_different.append(
                        f"{day} {r.consensus:f}, kept {occ['forecast'].normalize():f}"
                    )
                continue
            conn.execute(
                update(EventOccurrence)
                .where(EventOccurrence.id == occ["id"])
                .values(forecast=r.consensus)
            )
            out.filled += 1
    return out


def _clock(at: datetime) -> str:
    return f"{at.astimezone(NEW_YORK):%H:%M}"
