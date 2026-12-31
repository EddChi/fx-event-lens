"""Get a release ready for its page as soon as its hour is over (spec section 40).

The scheduled update stores prices three times a day, so a 13:30 release would have no graph
until after 16:37. The alerts pass calls `prepare` just before it sends the summary, about 62
minutes after the release, so that the page the message links to has something to show:

1. The release itself, if it is not stored yet. FRED and the ONS add theirs with the figures, at
   the next update. Until then it is taken from the official release calendar, and only when
   that has the same event at the same minute as the alert. A release that Forex Factory alone
   puts at this time is left to the update.
2. Its forecast from the calendar, if it has none.
3. Its M1 prices from 31 minutes before until now, and its reaction, for each pair it moves.

The next update fetches the rest of the two hours after the release and the published figure,
and works everything out again. Running this twice gives the same rows.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import Engine, insert, select, update
from sqlalchemy.engine import Connection

from fxlens.compute_reactions import store_reaction
from fxlens.db.models import Candle, EventDefinition, EventOccurrence, ScheduledRelease
from fxlens.db.session import upsert
from fxlens.domain.calendar import headline_code, parse_figure
from fxlens.domain.transforms import TRANSFORMS
from fxlens.ingest_prices import CANDLE_KEY, dedupe
from fxlens.pairs import PAIRS
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_candles
from fxlens.sources.ons import ONS_EVENTS
from fxlens.upcoming import Upcoming, upcoming_events

GRANULARITY = "M1"
BEFORE, AFTER = timedelta(minutes=31), timedelta(minutes=121)  # the window `fxlens update` stores

Prepare = Callable[[datetime, datetime], None]  # release time, now


def _unit(conn: Connection, code: str) -> str | None:
    if code in ONS_EVENTS:
        return ONS_EVENTS[code].unit
    transform = conn.scalar(
        select(EventDefinition.value_transform).where(EventDefinition.code == code)
    )
    return TRANSFORMS[transform][1] if transform else None


def _store_release(
    conn: Connection, code: str, lines: list[Upcoming], at: datetime, now: datetime
) -> int | None:
    """The id of the event's release at this time, added first if the official calendar has it."""
    row = conn.execute(
        select(EventOccurrence.id, EventOccurrence.forecast).where(
            EventOccurrence.event_code == code, EventOccurrence.release_at_utc == at
        )
    ).first()
    headline = [e for e in lines if headline_code(e.currency, e.title) == code]
    forecast = parse_figure(headline[0].forecast or "") if headline else None
    if row is not None:
        if row.forecast is None and forecast is not None:
            conn.execute(
                update(EventOccurrence)
                .where(EventOccurrence.id == row.id)
                .values(forecast=forecast)
            )
        return row.id
    source = conn.scalar(
        select(ScheduledRelease.source).where(
            ScheduledRelease.event_code == code, ScheduledRelease.release_at_utc == at
        )
    )
    if source is None:
        return None
    return conn.scalar(
        insert(EventOccurrence)
        .values(
            event_code=code,
            release_at_utc=at,
            forecast=forecast,
            unit=_unit(conn, code),
            source=source,
            fetched_at=now,
        )
        .returning(EventOccurrence.id)
    )


def prepare_release(engine: Engine, client: OandaClient, at: datetime, now: datetime) -> None:
    """Store what the page of each tracked high-impact release at `at` needs."""
    occurrences: dict[str, tuple[int, str]] = {}  # event code -> occurrence id, currency
    with engine.begin() as conn:
        events = upcoming_events(conn, at, at + timedelta(minutes=1), {"USD", "GBP"}, {"high"})
        for code in dict.fromkeys(e.event_code for e in events if e.event_code):
            lines = [e for e in events if e.event_code == code]
            stored = _store_release(conn, code, lines, at, now)
            if stored is not None:
                occurrences[code] = (stored, lines[0].currency)
    for pair, currencies in PAIRS.items():
        ids = [i for i, currency in occurrences.values() if currency in currencies]
        if not ids:
            continue
        window = CandleRequest(pair, GRANULARITY, at - BEFORE, min(at + AFTER, now))
        rows = dedupe(parse_candles(client.fetch(window), pair, GRANULARITY))
        with engine.begin() as conn:
            upsert(
                conn,
                Candle.__table__,
                [r for r in rows if r["complete"]],
                key=CANDLE_KEY,
                update=[c.name for c in Candle.__table__.columns if c.name not in CANDLE_KEY],
            )
            for occurrence_id in ids:
                store_reaction(conn, occurrence_id, at, pair, now)


def oanda_prepare(engine: Engine, client: OandaClient) -> Prepare:
    return lambda at, now: prepare_release(engine, client, at, now)
