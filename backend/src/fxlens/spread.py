"""The spread around past releases of one event, from stored M1 bid/ask candles.
The rules are in domain/spread.py. Read-only."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine, select

from fxlens.backtest import _utc, load_quotes
from fxlens.db.models import EventOccurrence
from fxlens.domain.spread import (
    BACK_WITHIN,
    NORMAL_MINUTES,
    ReleaseSpread,
    SpreadSummary,
    release_spread,
    summarise_spreads,
)

# Candles needed: from the first "normal" minute to T + 60, plus the minute before each.
START = timedelta(minutes=NORMAL_MINUTES.start - 1)
END = timedelta(minutes=BACK_WITHIN)


@dataclass(frozen=True)
class EventSpread:
    occurrence_id: int
    spread: ReleaseSpread


@dataclass(frozen=True)
class SpreadResult:
    releases: list[EventSpread]  # newest first; releases with no candles are left out
    summary: SpreadSummary


def event_spreads(
    engine: Engine, code: str, pair: str, now: datetime, limit: int = 24
) -> SpreadResult:
    """The latest `limit` finished releases of an event (finished: T + 60 has passed)."""
    out: list[EventSpread] = []
    with engine.connect() as conn:
        rows = conn.execute(
            select(EventOccurrence.id, EventOccurrence.release_at_utc)
            .where(
                EventOccurrence.event_code == code,
                EventOccurrence.release_at_utc <= now - END,
            )
            .order_by(EventOccurrence.release_at_utc.desc())
            .limit(limit)
        ).all()
        for occurrence_id, release_at in rows:
            t0 = _utc(release_at)
            quotes = load_quotes(conn, pair, t0 + START, t0 + END)
            if quotes:
                out.append(EventSpread(occurrence_id, release_spread(quotes, t0)))
    return SpreadResult(out, summarise_spreads([e.spread for e in out]))
