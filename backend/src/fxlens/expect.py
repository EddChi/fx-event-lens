"""Reads the stored releases, forecasts, reactions and prices for domain/expect.py. Read-only."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Connection, Engine, and_, select

from fxlens.db.models import Candle, EventDefinition, EventOccurrence, ReactionMetric
from fxlens.domain.expect import Expect, Past, Size, expect, size
from fxlens.domain.reactions import PIP
from fxlens.domain.transforms import surprise
from fxlens.recent import RECENT_FROM
from fxlens.shared import shared_minutes

# Events with past forecasts, where a higher figure should help the dollar.
FORECAST_EVENTS = (
    "US_NFP", "US_CPI", "US_PCE", "US_GDP", "US_RETAIL", "US_PPI", "US_JOLTS", "US_ADP",
    "US_ISM_MFG", "US_ISM_SVC", "US_UMICH", "US_CB_CONF",
)  # fmt: skip
HALF_HOUR = timedelta(minutes=30)
ONE_MIN = timedelta(minutes=1)


@dataclass(frozen=True)
class EventExpect:
    since: datetime | None  # the oldest release counted
    recent: Size | None  # since 2025, like every other typical move on the site
    all_years: Size | None
    shared: int  # releases out in the same minute as another tracked event
    patterns: Expect


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def _closes(conn: Connection, pair: str, minutes: Sequence[datetime]) -> dict[datetime, Decimal]:
    rows = conn.execute(
        select(Candle.ts_utc, Candle.c).where(
            and_(
                Candle.instrument == pair,
                Candle.granularity == "M1",
                Candle.complete.is_(True),
                Candle.ts_utc.in_(minutes),
            )
        )
    )
    return {_utc(ts): c for ts, c in rows}


def run_expect(engine: Engine, code: str, pair: str, now: datetime) -> EventExpect:
    """Every stored release of the event that has a reaction for `pair`."""
    with engine.connect() as conn:
        currency = conn.scalar(select(EventDefinition.currency).where(EventDefinition.code == code))
        rows = conn.execute(
            select(
                EventOccurrence.release_at_utc,
                EventOccurrence.actual,
                EventOccurrence.forecast,
                EventOccurrence.unit,
                ReactionMetric.pips_t1,
                ReactionMetric.pips_t60,
            )
            .join(ReactionMetric, ReactionMetric.occurrence_id == EventOccurrence.id)
            .where(
                EventOccurrence.event_code == code,
                EventOccurrence.release_at_utc <= now,
                ReactionMetric.instrument == pair,
            )
            .order_by(EventOccurrence.release_at_utc)
        ).all()
        times = [_utc(r.release_at_utc) for r in rows]
        shared = shared_minutes(conn, code)
        # The close of the candle stamped a minute earlier is the price at that instant.
        offsets = (-HALF_HOUR, timedelta(0), HALF_HOUR)
        closes = _closes(conn, pair, [t + o - ONE_MIN for t in times for o in offsets])

    # The pair falls when the dollar gains, and rises when the pound does.
    sign = 1 if pair.startswith(str(currency)) else -1
    past = []
    for t, r in zip(times, rows, strict=True):
        before, at, after = (closes.get(t + o - ONE_MIN) for o in offsets)
        known = code in FORECAST_EVENTS and r.actual is not None and r.forecast is not None
        past.append(
            Past(
                release_at=t,
                surprise=surprise(r.actual, r.forecast, r.unit) if known else None,
                gain_t1=None if r.pips_t1 is None else sign * r.pips_t1,
                gain_t60=None if r.pips_t60 is None else sign * r.pips_t60,
                size_before=None if before is None or at is None else abs(at - before) / PIP,
                size_after=None if after is None or at is None else abs(after - at) / PIP,
            )
        )
    moves = [(p.release_at, p.gain_t60) for p in past if p.gain_t60 is not None]
    return EventExpect(
        since=times[0] if times else None,
        recent=size([m for t, m in moves if t >= RECENT_FROM]),
        all_years=size([m for _, m in moves]),
        shared=sum(t in shared for t in times),
        patterns=expect(past),
    )
