"""The price paths of an event's latest releases, from stored M1 candles. The rules are in
domain/paths.py. Read-only."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select

from fxlens.compute_reactions import LOOKBACK, _utc, load_bars
from fxlens.db.models import EventOccurrence
from fxlens.domain.paths import PATH_MINUTES, move_path

START = timedelta(minutes=PATH_MINUTES.start) - LOOKBACK
END = timedelta(minutes=PATH_MINUTES.stop - 1)


@dataclass(frozen=True)
class ReleasePath:
    occurrence_id: int
    release_at: datetime
    moves: list[Decimal | None]


def event_paths(
    engine: Engine,
    code: str,
    pair: str,
    now: datetime,
    limit: int = 12,
    include: int | None = None,
) -> list[ReleasePath]:
    """The latest `limit` finished releases, newest first, and the one with id `include` if it
    is older. Those with no prices are left out."""
    out: list[ReleasePath] = []
    with engine.connect() as conn:
        finished = (
            select(EventOccurrence.id, EventOccurrence.release_at_utc)
            .where(EventOccurrence.event_code == code, EventOccurrence.release_at_utc <= now - END)
            .order_by(EventOccurrence.release_at_utc.desc())
        )
        rows = conn.execute(finished.limit(limit)).all()
        if include is not None and include not in {i for i, _ in rows}:
            rows += conn.execute(finished.where(EventOccurrence.id == include)).all()
        for occurrence_id, release_at in rows:
            t0 = _utc(release_at)
            moves = move_path(load_bars(conn, pair, t0 + START, t0 + END), t0)
            if moves is not None:
                out.append(ReleasePath(occurrence_id, t0, moves))
    return out
