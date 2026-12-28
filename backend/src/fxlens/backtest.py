"""`fxlens backtest` and the entry and exit grid: run one rule, or several, over every
past release of the chosen events, using stored M1 candles with bid and ask. The rule and
the cost model are in domain/backtest.py. Read-only: nothing is written to the database."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, and_, select

from fxlens.db.models import Candle, EventDefinition, EventOccurrence
from fxlens.domain.backtest import Quote, Rule, Summary, Trade, first_minute, simulate, summarise
from fxlens.pairs import PAIRS
from fxlens.recent import RECENT_FROM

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


def _releases(conn, codes: list[str]) -> list[tuple[str, datetime]]:
    """(event code, release time) since RECENT_FROM, oldest first. Two events at the
    same time are one price move, so only the first is kept."""
    occurrences = conn.execute(
        select(EventOccurrence.event_code, EventOccurrence.release_at_utc)
        .where(EventOccurrence.event_code.in_(codes), EventOccurrence.release_at_utc >= RECENT_FROM)
        .order_by(EventOccurrence.release_at_utc)
    ).all()
    out: list[tuple[str, datetime]] = []
    seen: set[datetime] = set()
    for code, release_at in occurrences:
        t0 = _utc(release_at)
        if t0 not in seen:
            seen.add(t0)
            out.append((code, t0))
    return out


def run_backtest(
    engine: Engine, rule: Rule, pair: str, events: list[str] | None, now: datetime
) -> BacktestResult:
    """Every finished release of `events` (all events in the pair's currencies if None)."""
    return run_grid(engine, [rule], pair, events, now)[0]


def run_grid(
    engine: Engine, rules: list[Rule], pair: str, events: list[str] | None, now: datetime
) -> list[BacktestResult]:
    """Several rules over the same releases, one result per rule in the same order. The
    prices of each release are read once, for the widest window, and each rule only sees
    its own window, so every result is the same as run_backtest gives for that rule."""
    if pair not in PAIRS:
        raise ValueError(f"Unknown pair {pair!r}, expected one of {', '.join(PAIRS)}")
    if not rules:
        return []
    trades: list[list[EventTrade]] = [[] for _ in rules]
    no_candles = [0] * len(rules)
    widest_start = min(first_minute(r) for r in rules)
    with engine.connect() as conn:
        codes = events if events else event_codes_for(conn, pair)
        for code, t0 in _releases(conn, codes):
            finished = [i for i, r in enumerate(rules) if t0 + timedelta(minutes=r.exit) <= now]
            if not finished:
                continue  # no rule's trade would have closed yet
            end = max(rules[i].exit for i in finished)
            quotes = load_quotes(
                conn, pair, t0 + timedelta(minutes=widest_start), t0 + timedelta(minutes=end)
            )
            for i in finished:
                rule = rules[i]
                start = t0 + timedelta(minutes=first_minute(rule))
                stop = t0 + timedelta(minutes=rule.exit)
                own = [q for q in quotes if start <= q.ts < stop]
                if not own:
                    no_candles[i] += 1
                    continue
                trades[i].append(EventTrade(code, simulate(own, t0, rule)))
    return [
        BacktestResult(rule, pair, ts, summarise([t.trade for t in ts]), nc)
        for rule, ts, nc in zip(rules, trades, no_candles, strict=True)
    ]
