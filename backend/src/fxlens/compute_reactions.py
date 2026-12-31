"""`fxlens compute reactions`: reaction metrics for every past release of an event.

Reads stored M1 candles (run `fxlens ingest prices --event ...` first) and upserts one
reaction_metrics row per release and instrument, so re-running replaces the same rows.
Releases with no stored candles near them are skipped, not stored.
"""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, and_, select
from sqlalchemy.engine import Connection

from fxlens.db.models import Candle, EventOccurrence, ReactionMetric
from fxlens.db.session import upsert
from fxlens.domain.reactions import WINDOW, Bar, Reaction, reaction_metrics

GRANULARITY = "M1"
LOOKBACK = timedelta(minutes=10)
SETTLED_AFTER = timedelta(days=7)


@dataclass(frozen=True)
class ReleaseResult:
    occurrence_id: int
    release_at_utc: datetime
    reaction: Reaction | None  # None when there were no candles to use


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def load_bars(conn, instrument: str, start: datetime, end: datetime) -> list[Bar]:
    rows = conn.execute(
        select(Candle.ts_utc, Candle.h, Candle.l, Candle.c)
        .where(
            and_(
                Candle.instrument == instrument,
                Candle.granularity == GRANULARITY,
                Candle.complete.is_(True),
                Candle.ts_utc >= start,
                Candle.ts_utc < end,
            )
        )
        .order_by(Candle.ts_utc)
    ).all()
    return [Bar(_utc(ts), h, low, c) for ts, h, low, c in rows]


def settled_releases(engine: Engine, instrument: str, now: datetime) -> dict[str, set[datetime]]:
    """Release times by event whose reaction is stored and older than SETTLED_AFTER. Their
    prices no longer change, so `fxlens update` leaves them alone."""
    out: dict[str, set[datetime]] = defaultdict(set)
    with engine.connect() as conn:
        for code, release_at in conn.execute(
            select(EventOccurrence.event_code, EventOccurrence.release_at_utc)
            .join(ReactionMetric, ReactionMetric.occurrence_id == EventOccurrence.id)
            .where(
                ReactionMetric.instrument == instrument,
                EventOccurrence.release_at_utc < now - SETTLED_AFTER,
            )
        ):
            out[code].add(_utc(release_at))
    return out


def store_reaction(
    conn: Connection, occurrence_id: int, t0: datetime, instrument: str, now: datetime
) -> Reaction | None:
    """Work out one release's reaction from stored candles and store it. None without candles."""
    bars = load_bars(conn, instrument, t0 - LOOKBACK, t0 + WINDOW)
    if not bars:
        return None
    reaction = reaction_metrics(bars, t0)
    row = {
        "occurrence_id": occurrence_id,
        "instrument": instrument,
        **reaction.metrics(),
        "null_reason": reaction.null_reason,
        "computed_at": now,
    }
    upsert(
        conn,
        ReactionMetric.__table__,
        [row],
        key=("occurrence_id", "instrument"),
        update=[k for k in row if k not in ("occurrence_id", "instrument")],
    )
    return reaction


def compute_reactions(
    engine: Engine,
    event_code: str,
    instrument: str,
    now: datetime,
    skip: Collection[datetime] = (),
) -> list[ReleaseResult]:
    """Every finished release of the event, except those at a time in `skip`."""
    results = []
    with engine.begin() as conn:
        occurrences = conn.execute(
            select(EventOccurrence.id, EventOccurrence.release_at_utc)
            .where(EventOccurrence.event_code == event_code)
            .order_by(EventOccurrence.release_at_utc)
        ).all()
        for occ_id, release_at in occurrences:
            t0 = _utc(release_at)
            if t0 + WINDOW > now or t0 in skip:
                continue  # the hour after the release has not finished yet, or nothing to do
            results.append(
                ReleaseResult(occ_id, t0, store_reaction(conn, occ_id, t0, instrument, now))
            )
    return results
