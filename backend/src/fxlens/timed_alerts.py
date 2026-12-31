"""The alerts pass as it runs online (docs/hosting.md, spec section 28).

Supabase Cron calls POST /api/jobs/alerts every 5 minutes. Each call does what one pass of
`fxlens alerts watch` does: alerts, summaries, paper trading, price alerts, then the pretend
spike trades. What differs online:

- Nothing is kept on disk between calls, so the calendar guard reads the database.
- A call can overlap a slow earlier one, so a database lock lets only one work at a time.
- One failing part does not stop the others. The next call tries again.
- In silent mode everything is recorded as usual but no Telegram message goes out, so the
  times can be compared with the computer that still sends them. Price alerts are left
  alone then: a level goes off only once, and it should not be used up unseen.
"""

import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests
from sqlalchemy import Engine, func, select, text

from fxlens.alerts import REFETCH_GAP, STALE_CALENDAR, check
from fxlens.db.models import CalendarSnapshot, IngestRun
from fxlens.db.runs import record_latest_run, record_run
from fxlens.debrief import Prepare
from fxlens.ingest_calendar import ingest_calendar
from fxlens.paper import FetchQuotes, run_paper
from fxlens.price_alerts import FetchMinutes, run_price_alerts
from fxlens.sources.forexfactory import FeedBlocked
from fxlens.sources.telegram import TelegramError
from fxlens.spikes import run_spikes
from fxlens.summaries import FetchBars, summarise

COMMAND = "timed alerts"  # in ingest_runs, one row, replaced by each pass
CALENDAR = "ingest calendar"  # the same name `fxlens update` uses
CALENDAR_TRY = "timed calendar try"
# One minute more than the local alerts: a call that starts a moment before :15 or :45 by the
# server's clock must still see the release on the hour or half hour.
LEAD = timedelta(minutes=16)
CALENDAR_TOO_OLD = timedelta(hours=24)  # by then the alerts may be missing releases
LOCK = 20261223  # any fixed number that nothing else in this database uses


@dataclass
class PassResult:
    alerts: int = 0
    summaries: int = 0
    paper: int = 0
    prices: int = 0
    spikes: int = 0
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    busy: bool = False  # an earlier call was still working, so this one did nothing


@contextmanager
def _only_one(engine: Engine) -> Iterator[bool]:
    """True while this call holds the lock. The lock ends with the transaction, which also
    works through Supabase's transaction pooler."""
    if engine.dialect.name != "postgresql":
        yield True
        return
    with engine.begin() as conn:
        yield bool(conn.scalar(text("select pg_try_advisory_xact_lock(:n)"), {"n": LOCK}))


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def last_run(engine: Engine, command: str) -> datetime | None:
    with engine.connect() as conn:
        found = conn.scalar(
            select(func.max(IngestRun.finished_at)).where(IngestRun.command == command)
        )
    return None if found is None else _utc(found)


def calendar_fetched_at(engine: Engine) -> datetime | None:
    """When the calendar was last fetched. An unchanged calendar adds no snapshot, so
    successful fetches count as well."""
    with engine.connect() as conn:
        snapshot = conn.scalar(select(func.max(CalendarSnapshot.fetched_at)))
    times = [t for t in (snapshot and _utc(snapshot), last_run(engine, CALENDAR)) if t]
    return max(times, default=None)


def refresh_calendar(engine: Engine, fetch: Callable[[], str], now: datetime) -> str | None:
    """Fetch the calendar when nothing has fetched it for 6 hours, trying at most every 30
    minutes. Returns a note, or None when it was fresh enough."""
    fetched = calendar_fetched_at(engine)
    if fetched is not None and now - fetched < STALE_CALENDAR:
        return None
    tried = last_run(engine, CALENDAR_TRY)
    if tried is not None and now - tried < REFETCH_GAP:
        return None
    record_latest_run(engine, CALENDAR_TRY, "", now)
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = ingest_calendar(engine, fetch, Path(folder), now)
    except (FeedBlocked, requests.RequestException) as err:
        return f"calendar refresh failed: {type(err).__name__}"
    note = f"{len(result.events)} events"
    record_run(engine, CALENDAR, note, now)
    return f"calendar refreshed: {note}"


def run_pass(
    engine: Engine,
    send: Callable[[str], None] | None,
    fetch_calendar: Callable[[], str],
    fetch_bars: FetchBars,
    fetch_quotes: FetchQuotes,
    fetch_minutes: FetchMinutes,
    now: datetime,
    prepare: Prepare | None = None,
    site_url: str | None = None,
) -> PassResult:
    """One pass. send=None is silent mode: record everything, send nothing."""
    deliver = send or (lambda _text: None)
    result = PassResult()

    def part(name: str, work: Callable[[], list[str]]) -> int:
        try:
            return len(work())
        except TelegramError as err:  # its text never holds the token
            result.errors.append(f"{name}: {err}")
        except Exception as err:  # the type only: a message could hold an address or a key
            result.errors.append(f"{name}: {type(err).__name__}")
        return 0

    def calendar() -> list[str]:
        note = refresh_calendar(engine, fetch_calendar, now)
        if note:
            result.notes.append(note)
        fetched = calendar_fetched_at(engine)
        if fetched is None or now - fetched > CALENDAR_TOO_OLD:
            result.errors.append("calendar: no successful fetch in the last 24 hours")
        return []

    def ready(release_at: datetime, at: datetime) -> None:
        part("debrief", lambda: prepare(release_at, at) or [])  # type: ignore[misc]

    with _only_one(engine) as mine:
        if not mine:
            result.busy = True
            return result
        part("calendar", calendar)
        result.alerts = part("alerts", lambda: check(engine, deliver, now, LEAD))
        result.summaries = part(
            "summaries",
            lambda: summarise(engine, deliver, fetch_bars, now, prepare and ready, site_url),
        )
        result.paper = part("paper", lambda: run_paper(engine, deliver, fetch_quotes, now))
        if send is not None:
            result.prices = part(
                "prices", lambda: run_price_alerts(engine, send, fetch_minutes, now)
            )
        result.spikes = part("spikes", lambda: run_spikes(engine, deliver, fetch_minutes, now))
        if not result.errors:
            record_latest_run(engine, COMMAND, "silent" if send is None else "live", now)
    return result
