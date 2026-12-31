"""Eddy's own Coinbase trades (spec section 39): storing an export, adding the market's rate at
each trade, and the record shown on the site. The trades are private: they live in the database
only, never in the repo, a log line or a test."""

from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import requests
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from fxlens.db.models import Candle, CoinbaseMove, EventDefinition, EventOccurrence
from fxlens.db.session import upsert
from fxlens.domain import coinbase as cb
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_candles

PAIR = "GBP_USD"
STALE = timedelta(minutes=5)  # the same limit as the reaction metrics (spec section 6.2)
JOIN = timedelta(hours=3)  # trades this close together share one request
MAX_REQUESTS = 1500  # in one run, so a long history cannot hold up the update
WORKERS = 4  # as in update.py, inside OANDA's limits
SAME_TRADE = timedelta(seconds=2)
BATCH = 500


@dataclass(frozen=True)
class Imported:
    added: int
    known: int  # stored before
    unread: Counter[str]  # USDC rows that were not understood, by type


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def import_export(engine: Engine, text: str, now: datetime) -> Imported:
    """Store the USDC rows of one export. Importing the same rows again changes nothing."""
    parsed = cb.parse_export(text)
    with engine.begin() as conn:
        rows = conn.execute(
            select(
                CoinbaseMove.key,
                CoinbaseMove.at_utc,
                CoinbaseMove.kind,
                CoinbaseMove.usdc,
                CoinbaseMove.source,
            )
        ).all()
        keys = {r.key for r in rows}
        # A trade can be in the transaction history and in a Pro report, with different ids.
        others: dict[tuple[str, Decimal], list[tuple[datetime, str]]] = {}
        for r in rows:
            others.setdefault((r.kind, Decimal(r.usdc)), []).append((_utc(r.at_utc), r.source))
        new = {
            m.key: m
            for m in parsed.moves
            if m.key not in keys
            and not any(
                source != m.source and abs(at - m.at) <= SAME_TRADE
                for at, source in others.get((m.kind, m.usdc.quantize(Decimal("1e-8"))), ())
            )
        }
        values = [
            {
                "key": m.key,
                "at_utc": m.at,
                "kind": m.kind,
                "usdc": m.usdc,
                "gbp": m.gbp,
                "fee": m.fee,
                "source": m.source,
                "imported_at": now,
            }
            for m in new.values()
        ]
        for i in range(0, len(values), BATCH):
            upsert(conn, CoinbaseMove.__table__, values[i : i + BATCH], ["key"])
    return Imported(len(new), len(parsed.moves) - len(new), parsed.unread)


def delete_all(engine: Engine) -> int:
    with engine.begin() as conn:
        return conn.execute(delete(CoinbaseMove)).rowcount


def add_market_rates(engine: Engine, oanda: OandaClient, now: datetime) -> tuple[int, int]:
    """Look up GBP/USD at every trade that has not been looked up yet: the middle price of the
    last minute that ended by then. Gives how many were looked up and how many are left."""
    with engine.connect() as conn:
        todo = [
            (r.key, _utc(r.at_utc))
            for r in conn.execute(
                select(CoinbaseMove.key, CoinbaseMove.at_utc)
                .where(
                    CoinbaseMove.kind.in_([cb.BUY, cb.SELL]),
                    CoinbaseMove.priced_at.is_(None),
                    CoinbaseMove.at_utc <= now - STALE,
                )
                .order_by(CoinbaseMove.at_utc.desc())
            )
        ]
    groups: list[list[tuple[str, datetime]]] = []
    for trade in todo:  # newest first
        if groups and groups[-1][0][1] - trade[1] <= JOIN:
            groups[-1].append(trade)
        else:
            groups.append([trade])

    def look_up(group: list[tuple[str, datetime]]) -> dict[str, Decimal | None]:
        start = group[-1][1].replace(second=0, microsecond=0) - STALE - timedelta(minutes=1)
        payload = oanda.fetch(CandleRequest(PAIR, "M1", start, group[0][1]))
        closes = {c["ts_utc"]: c["c"] for c in parse_candles(payload, PAIR, "M1") if c["complete"]}
        out = {}
        for key, at in group:
            ended = at.replace(second=0, microsecond=0)
            times = [ended - timedelta(minutes=n) for n in range(1, 6)]
            out[key] = next((closes[t] for t in times if t in closes), None)
        return out

    done, error = 0, None
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        jobs = [pool.submit(look_up, g) for g in groups[:MAX_REQUESTS]]
        for i in range(0, len(jobs), 100):  # store as it goes, so a stopped run is not lost
            values = []
            for job in jobs[i : i + 100]:
                try:
                    values += job.result().items()
                except requests.RequestException as err:
                    error = error or err
            _store_rates(engine, values, now)
            done += len(values)
    if error is not None:
        raise error
    return done, len(todo) - done


def _store_rates(engine: Engine, values: Sequence[tuple[str, Decimal | None]], now: datetime):
    if values:
        with Session(engine) as session, session.begin():
            session.execute(
                update(CoinbaseMove),
                [{"key": k, "gbp_usd": rate, "priced_at": now} for k, rate in values],
            )


@dataclass(frozen=True)
class TripRow:
    trip: cb.Trip
    bought_near: list[str]
    sold_near: list[str]


@dataclass(frozen=True)
class TradeRecord:
    trips: list[TripRow]  # newest first
    record: cb.Record
    groups: list[tuple[str, str, cb.Group]]  # heading, name, figures
    waiting: int  # trades whose market rate has not been looked up yet
    last_rate: tuple[datetime, Decimal] | None  # to value the USDC still held
    first: datetime | None
    last: datetime | None
    imported_at: datetime | None


def trade_record(conn: Session) -> TradeRecord:
    rows = conn.scalars(select(CoinbaseMove)).all()
    moves = [
        cb.Move(r.key, _utc(r.at_utc), r.kind, r.usdc, r.gbp, r.fee, r.source, r.gbp_usd)
        for r in rows
    ]
    record = cb.round_trips(moves)
    releases = []
    if moves:
        releases = [
            (_utc(at), name)
            for at, name in conn.execute(
                select(EventOccurrence.release_at_utc, EventDefinition.name)
                .join(EventDefinition, EventDefinition.code == EventOccurrence.event_code)
                .where(EventOccurrence.release_at_utc >= min(m.at for m in moves) - cb.NEAR)
                .order_by(EventOccurrence.release_at_utc)
            )
        ]
    trips = [
        TripRow(t, cb.near(releases, t.opened), cb.near(releases, t.closed)) for t in record.trips
    ]
    at = conn.scalar(
        select(func.max(Candle.ts_utc)).where(Candle.instrument == PAIR, Candle.granularity == "M1")
    )
    rate = at and conn.scalar(
        select(Candle.c).where(
            Candle.instrument == PAIR, Candle.granularity == "M1", Candle.ts_utc == at
        )
    )
    return TradeRecord(
        trips=trips[::-1],
        record=record,
        groups=_groups(trips),
        waiting=sum(r.kind in (cb.BUY, cb.SELL) and r.priced_at is None for r in rows),
        last_rate=(_utc(at), rate) if rate else None,
        first=min((m.at for m in moves), default=None),
        last=max((m.at for m in moves), default=None),
        imported_at=max((_utc(r.imported_at) for r in rows), default=None),
    )


def _groups(trips: list[TripRow]) -> list[tuple[str, str, cb.Group]]:
    years = sorted({t.trip.closed.year for t in trips}, reverse=True)
    choices = [
        ("Coinbase's price", "Better than the market", lambda t: t.trip.swing is True),
        ("Coinbase's price", "About the same or worse", lambda t: t.trip.swing is False),
        ("Coinbase's price", "Not known", lambda t: t.trip.swing is None),
        ("When it was bought", "Within an hour of a release", lambda t: bool(t.bought_near)),
        ("When it was bought", "Any other time", lambda t: not t.bought_near),
        *(("Year sold", str(y), lambda t, y=y: t.trip.closed.year == y) for y in years),
    ]
    out = []
    for heading, name, belongs in choices:
        if group := cb.tally([t.trip for t in trips if belongs(t)]):
            out.append((heading, name, group))
    return out
