"""`fxlens ingest calendar`: snapshot the Forex Factory weekly feed.

Each fetch is archived under data/raw/forexfactory/. The parsed feed is stored in
calendar_snapshots, but only when it differs from the latest stored snapshot, so running
the command twice in a row adds at most one row. Snapshots are never updated or deleted,
which builds up a history of forecasts over time (spec section 4.2).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, func, insert, select

from fxlens.db.models import CalendarSnapshot
from fxlens.sources.forexfactory import CalendarEvent, parse_events, parse_feed_text

# The feed allows about 2 requests per 5 minutes. Refuse to fetch more often than this.
MIN_INTERVAL = timedelta(minutes=5)
STAMP = "%Y%m%dT%H%M%SZ"


class TooSoon(RuntimeError):
    pass


@dataclass(frozen=True)
class CalendarResult:
    events: list[CalendarEvent]
    stored: bool
    snapshot_count: int


def archive_dir(raw_dir: Path) -> Path:
    return raw_dir / "forexfactory" / "thisweek"


def last_fetch(raw_dir: Path) -> datetime | None:
    """Time of the newest archived fetch, read from the file name."""
    stamps = []
    folder = archive_dir(raw_dir)
    if folder.is_dir():
        for path in folder.iterdir():
            try:
                stamps.append(datetime.strptime(path.stem, STAMP).replace(tzinfo=UTC))
            except ValueError:
                continue
    return max(stamps, default=None)


def archive(raw_dir: Path, fetched_at: datetime, text: str) -> Path:
    """Save the body exactly as received. Non-JSON bodies (block pages) are kept too."""
    suffix = ".json" if text.lstrip().startswith(("[", "{")) else ".txt"
    path = archive_dir(raw_dir) / f"{fetched_at.strftime(STAMP)}{suffix}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def ingest_calendar(
    engine: Engine,
    fetch: Callable[[], str],
    raw_dir: Path,
    now: datetime,
    force: bool = False,
) -> CalendarResult:
    previous_fetch = last_fetch(raw_dir)
    if not force and previous_fetch and now - previous_fetch < MIN_INTERVAL:
        wait = previous_fetch + MIN_INTERVAL - now
        raise TooSoon(
            f"Last fetch was at {previous_fetch:%H:%M:%S} UTC. Wait {int(wait.total_seconds())}s "
            "(the feed blocks clients that ask too often), or pass --force."
        )

    text = fetch()
    archive(raw_dir, now, text)
    payload = parse_feed_text(text)  # raises FeedBlocked for a block page

    with engine.begin() as conn:
        latest = conn.scalar(
            select(CalendarSnapshot.raw_json).order_by(CalendarSnapshot.id.desc()).limit(1)
        )
        stored = latest != payload
        if stored:
            conn.execute(insert(CalendarSnapshot).values(fetched_at=now, raw_json=payload))
        count = conn.scalar(select(func.count()).select_from(CalendarSnapshot))
    return CalendarResult(parse_events(payload), stored, count)
