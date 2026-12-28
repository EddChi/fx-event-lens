"""`fxlens ingest history`: past US release dates and first-print actuals from FRED.

For each FRED release date D of an event:
1. Read the series as published on D and as published the day before.
2. Keep D only if it added a new observation period. This drops releases that only
   revise old data, such as the second and third GDP estimates, so US_GDP stays the
   advance estimate.
3. actual = transform(newest, the one before) and previous = transform(the one before,
   the one before that), both as known on D. The forecast stays empty (spec 4.2, item 3).
4. Weekly jobless claims often come out in the same minute as a bigger figure, whose move
   they would be credited with. Those weeks are left out (SKIP_WHEN_SHARED).
"""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Connection, Engine, delete, select
from sqlalchemy.orm import Session

from fxlens.db.models import EventDefinition, EventOccurrence, ReactionMetric
from fxlens.db.session import upsert
from fxlens.domain.timeutil import local_to_utc
from fxlens.domain.transforms import TRANSFORMS
from fxlens.seed import read_time_exceptions
from fxlens.sources.fred import SOURCE, FredClient, parse_observations, parse_release_dates

# How much history to request per vintage. Enough for three quarterly GDP observations.
LOOKBACK = timedelta(days=550)

# Ingest these after the others, so that the releases they share a time with are stored.
SKIP_WHEN_SHARED = ("US_CLAIMS",)


@dataclass(frozen=True)
class HistoryResult:
    release_dates: int
    new_period_releases: int
    rows_for_event: int


def archive(raw_dir: Path, name: str, payload: dict) -> None:
    path = raw_dir / SOURCE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _month_index(d: date) -> int:
    return d.year * 12 + d.month


def _consecutive(before: date, after: date, transform: str) -> bool:
    """True when no period is missing between two observations."""
    if transform == "claims":
        return (after - before).days == 7
    step = 3 if transform == "annualised_pct_change" else 1
    return _month_index(after) - _month_index(before) == step


def first_print(
    today: list[tuple[date, Decimal]], day_before: list[tuple[date, Decimal]], transform: str
) -> dict | None:
    """Actual and previous as published on a release day, or None if no new period appeared.

    A change is only computed between consecutive periods (months, quarters for GDP, weeks for
    jobless claims).
    If a period is missing, for example October 2025 CPI, which was never published
    because of the US government shutdown, the value is left empty rather than
    computed over two periods.
    """
    if not today:
        return None
    newest_today = today[-1][0]
    newest_before = day_before[-1][0] if day_before else None
    if newest_before is not None and newest_today <= newest_before:
        return None

    func, unit = TRANSFORMS[transform]

    def change(i: int) -> Decimal | None:
        """Change from observation i-1 to observation i (negative indexes from the end)."""
        if len(today) < -i + 1:
            return None
        (d_prev, v_prev), (d_cur, v_cur) = today[i - 1], today[i]
        if not _consecutive(d_prev, d_cur, transform):
            return None
        return func(v_cur, v_prev)

    return {"actual": change(-1), "previous": change(-2), "unit": unit, "period": newest_today}


def load_definition(engine: Engine, event_code: str) -> EventDefinition:
    with Session(engine, expire_on_commit=False) as session:
        definition = session.get(EventDefinition, event_code)
    if definition is None:
        raise ValueError(f"Unknown event {event_code!r}. Run `fxlens seed` first.")
    d = definition
    if not (d.fred_release_id and d.fred_series_id and d.value_transform):
        raise ValueError(f"{event_code} has no FRED release, series or transform in the seeds.")
    return definition


def _leave_out_shared(conn: Connection, event_code: str, rows: list[dict]) -> list[dict]:
    """The rows whose time no other event has. One stored earlier, before the other event's
    release was, is removed with its reactions."""
    times = [r["release_at_utc"] for r in rows]
    shared = {
        t if t.tzinfo else t.replace(tzinfo=UTC)  # SQLite drops the zone
        for t in conn.scalars(
            select(EventOccurrence.release_at_utc).where(
                EventOccurrence.event_code != event_code,
                EventOccurrence.release_at_utc.in_(times),
            )
        )
    }
    stored = select(EventOccurrence.id).where(
        EventOccurrence.event_code == event_code, EventOccurrence.release_at_utc.in_(shared)
    )
    conn.execute(delete(ReactionMetric).where(ReactionMetric.occurrence_id.in_(stored)))
    conn.execute(delete(EventOccurrence).where(EventOccurrence.id.in_(stored)))
    return [r for r in rows if r["release_at_utc"] not in shared]


def ingest_history(
    engine: Engine,
    client: FredClient,
    event_code: str,
    since: date,
    until: date,
    raw_dir: Path,
    seeds_dir: Path,
) -> HistoryResult:
    d = load_definition(engine, event_code)
    payload = client.release_dates(d.fred_release_id, since, until)
    archive(raw_dir, f"release_dates/{d.fred_release_id}_{since}_{until}.json", payload)
    dates = [x for x in parse_release_dates(payload) if since <= x <= until]

    unusual = read_time_exceptions(seeds_dir)
    now = datetime.now(UTC)
    rows = []
    for day in dates:
        # One request for the release day and the day before (it halves the FRED calls).
        before = day - timedelta(days=1)
        v = client.vintages(d.fred_series_id, before, day, day - LOOKBACK)
        archive(raw_dir, f"observations/{d.fred_series_id}/{day}.json", v)
        values = first_print(
            parse_observations(v, as_of=day),
            parse_observations(v, as_of=before),
            d.value_transform,
        )
        if values is None:
            continue
        rows.append(
            {
                "event_code": event_code,
                "release_at_utc": local_to_utc(
                    day, unusual.get((event_code, day), d.release_time_local), d.release_tz
                ),
                "actual": values["actual"],
                "previous": values["previous"],
                "unit": values["unit"],
                "source": SOURCE,
                "fetched_at": now,
            }
        )

    with engine.begin() as conn:
        if event_code in SKIP_WHEN_SHARED:
            rows = _leave_out_shared(conn, event_code, rows)
        upsert(
            conn,
            EventOccurrence.__table__,
            rows,
            key=["event_code", "release_at_utc"],
            update=["actual", "previous", "unit", "source", "fetched_at"],
        )
        count = len(
            conn.execute(
                select(EventOccurrence.id).where(EventOccurrence.event_code == event_code)
            ).all()
        )
    return HistoryResult(len(dates), len(rows), count)
