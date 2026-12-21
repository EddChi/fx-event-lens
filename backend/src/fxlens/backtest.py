"""`fxlens backtest`: run one rule over every past release of the chosen events, using
stored M1 candles with bid and ask. The rule and the cost model are in domain/backtest.py.
Read-only: nothing is written to the database."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, and_, select

from fxlens.db.models import Candle, EventDefinition, EventOccurrence
from fxlens.domain.backtest import Quote, Rule, Summary, Trade, first_minute, simulate, summarise
from fxlens.pairs import PAIRS

GRANULARITY = "M1"


@dataclass(frozen=True)
class EventTrade:
    event_code: str
    trade: Trade


@dataclass(frozen=True)
class BacktestResult:
    rule: Rule
    pair: str
    trades: list[EventTrade]  # oldest first
    summary: Summary
    no_candles: int  # releases with no stored candles at all, left out of the trades


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def load_quotes(conn, pair: str, start: datetime, end: datetime) -> list[Quote]:
    rows = conn.execute(
        select(Candle.ts_utc, Candle.c, Candle.bid_c, Candle.ask_c)
        .where(
            and_(
                Candle.instrument == pair,
                Candle.granularity == GRANULARITY,
                Candle.complete.is_(True),
                Candle.ts_utc >= start,
                Candle.ts_utc < end,
            )
        )
        .order_by(Candle.ts_utc)
    ).all()
    return [Quote(_utc(ts), c, bid, ask) for ts, c, bid, ask in rows]


def event_codes_for(conn, pair: str) -> list[str]:
    """Events in the pair's currencies that have stored releases."""
    return sorted(
        conn.scalars(
            select(EventOccurrence.event_code)
            .join(EventDefinition, EventDefinition.code == EventOccurrence.event_code)
            .where(EventDefinition.currency.in_(PAIRS[pair]))
            .distinct()
        )
    )


def run_backtest(
    engine: Engine, rule: Rule, pair: str, events: list[str] | None, now: datetime
) -> BacktestResult:
    """Every finished release of `events` (all events in the pair's currencies if None)."""
    if pair not in PAIRS:
        raise ValueError(f"Unknown pair {pair!r}, expected one of {', '.join(PAIRS)}")
    trades: list[EventTrade] = []
    no_candles = 0
    with engine.connect() as conn:
        codes = events if events else event_codes_for(conn, pair)
        occurrences = conn.execute(
            select(EventOccurrence.event_code, EventOccurrence.release_at_utc)
            .where(EventOccurrence.event_code.in_(codes))
            .order_by(EventOccurrence.release_at_utc)
        ).all()
        seen: set[datetime] = set()
        for code, release_at in occurrences:
            t0 = _utc(release_at)
            if t0 + timedelta(minutes=rule.exit) > now:
                continue  # the trade would not have closed yet
            if t0 in seen:
                continue  # two events at the same time are one price move, one trade
            seen.add(t0)
            start = t0 + timedelta(minutes=first_minute(rule))
            quotes = load_quotes(conn, pair, start, t0 + timedelta(minutes=rule.exit))
            if not quotes:
                no_candles += 1
                continue
            trades.append(EventTrade(code, simulate(quotes, t0, rule)))
    return BacktestResult(rule, pair, trades, summarise([t.trade for t in trades]), no_candles)
