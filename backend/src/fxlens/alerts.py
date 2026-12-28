"""`fxlens alerts`: a Telegram message shortly before each high-impact USD or GBP release.

One pass (`check`) looks at the same upcoming list as the This Week page. Releases due
within the lead time (15 minutes by default) that have not been announced yet get one
message per release time, listing every event at that time with its forecast and previous,
plus how GBP/USD has moved after past releases of the same event. Each release time is
recorded in alerts_sent once the message has gone, so it is never sent twice.

The calendar comes from the stored Forex Factory snapshots. If the newest one is old (for
example on a Monday morning before the first scheduled update), a pass fetches a fresh one
first, at most once every 30 minutes.
"""

import statistics
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from sqlalchemy import Engine, func, insert, select
from sqlalchemy.engine import Connection

from fxlens.db.models import (
    AlertSent,
    CalendarSnapshot,
    EventDefinition,
    EventOccurrence,
    ReactionMetric,
)
from fxlens.ingest_calendar import TooSoon, ingest_calendar, last_fetch
from fxlens.recent import RECENT_FROM
from fxlens.sources.forexfactory import FeedBlocked
from fxlens.upcoming import Upcoming, upcoming_events

UK = ZoneInfo("Europe/London")
INSTRUMENT = "GBP_USD"
LEAD = timedelta(minutes=15)
CURRENCIES = {"USD", "GBP"}
IMPACTS = {"high"}
STALE_CALENDAR = timedelta(hours=6)  # refresh the calendar when the newest snapshot is older
REFETCH_GAP = timedelta(minutes=30)  # and no fetch was tried in this long


@dataclass(frozen=True)
class PastMoves:
    releases: int
    median_t1: float | None  # median size of the move, ignoring direction, in pips
    median_t60: float | None
    median_range: float | None


def _median(values: list) -> float | None:
    values = [abs(float(v)) for v in values if v is not None]
    return round(statistics.median(values), 1) if values else None


def past_moves(conn: Connection, event_code: str, instrument: str = INSTRUMENT) -> PastMoves | None:
    rows = conn.execute(
        select(ReactionMetric.pips_t1, ReactionMetric.pips_t60, ReactionMetric.range_60)
        .join(EventOccurrence, EventOccurrence.id == ReactionMetric.occurrence_id)
        .where(
            EventOccurrence.event_code == event_code,
            EventOccurrence.release_at_utc >= RECENT_FROM,
            ReactionMetric.instrument == instrument,
        )
    ).all()
    if not rows:
        return None
    t1, t60, rng = zip(*rows, strict=True)
    return PastMoves(len(rows), _median(list(t1)), _median(list(t60)), _median(list(rng)))


def due_releases(
    conn: Connection, now: datetime, lead: timedelta = LEAD
) -> dict[datetime, list[Upcoming]]:
    """Releases from now to now + lead that have not been announced yet.

    Run every minute, each release is announced when it is 14 to 15 minutes away. If the
    PC was asleep, it is announced as soon as a pass runs before the release.
    """
    events = upcoming_events(conn, now, now + lead, CURRENCIES, IMPACTS)
    sent = {
        t if t.tzinfo else t.replace(tzinfo=UTC)
        for t in conn.scalars(
            select(AlertSent.release_at_utc).where(AlertSent.release_at_utc >= now)
        )
    }
    groups: dict[datetime, list[Upcoming]] = {}
    for e in events:
        if e.release_at_utc not in sent:
            groups.setdefault(e.release_at_utc, []).append(e)
    return groups


def _pips(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def compose(conn: Connection, release_at: datetime, events: list[Upcoming], now: datetime) -> str:
    local = release_at.astimezone(UK)
    minutes = max(round((release_at - now).total_seconds() / 60), 0)
    lines = [f"In {minutes} min: {local:%H:%M} UK time, {local:%a} {local.day} {local:%b}", ""]
    for e in events:
        line = f"{e.currency} {e.title}"
        if e.forecast or e.previous:
            line += f": forecast {e.forecast or '-'}, previous {e.previous or '-'}"
        lines.append(line)

    names = dict(conn.execute(select(EventDefinition.code, EventDefinition.name)).all())
    for code in dict.fromkeys(e.event_code for e in events if e.event_code):
        moves = past_moves(conn, code)
        if moves is None:
            continue
        lines += [
            "",
            f"{names.get(code, code)}, last {moves.releases} releases, GBP/USD median move:",
            f"after 1 min {_pips(moves.median_t1)} pips, "
            f"after 60 min {_pips(moves.median_t60)} pips, "
            f"60 min range {_pips(moves.median_range)} pips",
        ]
    return "\n".join(lines)


def refresh_calendar_if_stale(
    engine: Engine, fetch: Callable[[], str], raw_dir: Path, now: datetime
) -> str | None:
    """Fetch the calendar when the newest snapshot is old. Returns a note for the log."""
    with engine.connect() as conn:
        newest = conn.scalar(select(func.max(CalendarSnapshot.fetched_at)))
    if newest is not None:
        newest = newest if newest.tzinfo else newest.replace(tzinfo=UTC)
        if now - newest < STALE_CALENDAR:
            return None
    tried = last_fetch(raw_dir)
    if tried is not None and now - tried < REFETCH_GAP:
        return None
    try:
        result = ingest_calendar(engine, fetch, raw_dir, now)
    except (TooSoon, FeedBlocked, requests.RequestException) as err:
        return f"calendar refresh skipped: {err}"
    return f"calendar refreshed: {len(result.events)} events"


def check(
    engine: Engine,
    send: Callable[[str], None] | None,
    now: datetime,
    lead: timedelta = LEAD,
) -> list[str]:
    """One pass. Sends (or, with send=None, only returns) each due message."""
    with engine.connect() as conn:
        groups = due_releases(conn, now, lead)
        messages = [(t, compose(conn, t, events, now)) for t, events in sorted(groups.items())]
    for release_at, text in messages:
        if send is None:
            continue
        send(text)  # raises on failure, so nothing is recorded and the next pass retries
        with engine.begin() as conn:
            conn.execute(
                insert(AlertSent).values(release_at_utc=release_at, sent_at=now, message=text)
            )
    return [text for _, text in messages]
