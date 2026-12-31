"""Pretend trades on Coinbase's USDC-GBP price spikes (spec section 39).

A pass (`run_spikes`) reads the one-minute candles since the last pass and works out what the
waiting order would have done. No order is ever placed and no Coinbase account is used.

Nothing has to be watching at the moment of a spike: Coinbase keeps the candles, so a machine
that was off catches up later, and every machine works out the same trades from START on.
(Candles some weeks old differ a little from the trades they were made of, checked 30 Dec
2026, so a machine that was off for weeks could end up with a slightly different record.)
`fxlens alerts check` and `watch` and the online timer run the pass and send the messages.
`fxlens update` runs a quiet one that stays LATE behind, so it never takes a message away.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from fxlens.db.models import SpikeCheck, SpikeTradeRow
from fxlens.domain.price_alerts import PriceBar
from fxlens.domain.spikes import CLOSES, HOLD, MINUTE, STAKE, Order, SpikeTrade, hour_of, replay

UK = ZoneInfo("Europe/London")
PRODUCT = "USDC-GBP"
START = datetime(2026, 12, 30, tzinfo=UTC)  # the day after the study, so all of it is new
DELAY = timedelta(minutes=2)  # so that a minute's candle is final
LATE = timedelta(hours=6)  # older news is stored without a message
PAGE = timedelta(minutes=290)  # Coinbase gives at most 300 candles a request
CATCH_UP = timedelta(days=1)  # most to go through in one pass
# Normally holds the 30 minutes the first order needs, and leaves room for the rest of a pass
# in the same request.
WARM_UP = timedelta(minutes=165)

FetchMinutes = Callable[[str, datetime, datetime], list[PriceBar]]


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


@dataclass(frozen=True)
class Record:
    checked_to: datetime | None  # None: no pass has run yet
    order: Order | None
    trades: list[SpikeTrade]  # oldest first, the open one last


def load_record(conn: Connection) -> Record:
    row = conn.execute(select(*SpikeCheck.__table__.c)).one_or_none()
    trades = [
        SpikeTrade(
            _utc(t.bought_at),
            t.buy_price,
            t.target,
            None if t.sold_at is None else _utc(t.sold_at),
            t.sell_price,
            t.reached,
        )
        for t in conn.execute(select(*SpikeTradeRow.__table__.c).order_by(SpikeTradeRow.bought_at))
    ]
    if row is None:
        return Record(None, None, trades)
    order = (
        None if row.order_price is None else Order(_utc(row.set_at), row.normal, row.order_price)
    )
    return Record(_utc(row.checked_to), order, trades)


def _bars(fetch: FetchMinutes, begin: datetime, end: datetime) -> list[PriceBar]:
    """The minutes in [begin, end) plus enough before them to work out the first order."""
    first = hour_of(begin)
    start = first - WARM_UP
    bars: list[PriceBar] = []
    at = start
    while at < end:
        upto = min(at + PAGE, end)
        bars += fetch(PRODUCT, at, upto)
        at = upto
    while sum(b.ts < first for b in bars) < CLOSES and start > first - HOLD:
        earlier = max(start - PAGE, first - HOLD)
        bars = fetch(PRODUCT, earlier, start) + bars
        start = earlier
    return bars


def _pounds(value: Decimal) -> str:
    return f"{'-' if value < 0 else '+'}£{abs(value):.2f}"


def _clock(ts: datetime) -> str:
    local = ts.astimezone(UK)
    return f"{local:%H:%M} on {local:%a} {local.day} {local:%b}"


def _compose(closed: list[SpikeTrade], opened: SpikeTrade | None, before: list[SpikeTrade]) -> str:
    lines = ["Spike trades (pretend): USDC-GBP on Coinbase"]
    for t in closed:
        assert t.profit is not None and t.sold_at is not None
        end = "back at normal" if t.reached else "not back at normal after 24 hours"
        lines += [
            "",
            f"Bought at {t.buy_price:.4f} at {_clock(t.bought_at)}, sold at {t.sell_price:.4f} "
            f"at {_clock(t.sold_at)}, {end}.",
            f"Result {_pounds(t.profit)} on £{STAKE:,}.",
        ]
    if opened is not None:
        lines += [
            "",
            f"Bought at {opened.buy_price:.4f} at {_clock(opened.bought_at)}. Waiting to sell at "
            f"{opened.target:.4f}, for 24 hours at most.",
        ]
    done = [t.profit for t in [*before, *closed] if t.profit is not None]
    if done:
        won = sum(p > 0 for p in done)
        word = "trade" if len(done) == 1 else "trades"
        since = START.astimezone(UK)
        lines += [
            "",
            f"Record since {since.day} {since:%b}: {len(done)} {word}, {won} made money, "
            f"{_pounds(sum(done, Decimal(0)))} in all.",
        ]
    return "\n".join(lines)


def run_spikes(
    engine: Engine,
    send: Callable[[str], None] | None,
    fetch: FetchMinutes,
    now: datetime,
    dry_run: bool = False,
    min_age: timedelta = timedelta(0),
) -> list[str]:
    """One pass. Returns the messages it sent (dry_run: would send; send=None: only stores).

    A failed send raises before anything is stored, so the next pass tries again.
    """
    with engine.connect() as conn:
        record = load_record(conn)
    begin = record.checked_to or START
    limit = (now - max(DELAY, min_age)).replace(second=0, microsecond=0)
    end = min(limit, begin + CATCH_UP)
    if end <= begin:
        return []
    bars = _bars(fetch, begin, end)
    seen = [b.ts for b in bars if begin <= b.ts < end]
    # A minute without a trade has no candle, and neither has one Coinbase has yet to
    # publish. So go no further than the last candle, unless a whole day is empty.
    if seen:
        end = max(seen) + MINUTE
    elif end == limit:
        return []

    held = next((t for t in record.trades if t.sold_at is None), None)
    result = replay(bars, begin, end, held)
    before = [t for t in record.trades if t.sold_at is not None]
    fresh = [t for t in result.closed if t.sold_at is not None and now - t.sold_at < LATE]
    opened = result.open if result.open != held else None
    if opened is not None and now - opened.bought_at >= LATE:
        opened = None
    texts = []
    if send is not None or dry_run:
        old = [t for t in result.closed if t not in fresh]
        if fresh or opened is not None:
            texts.append(_compose(fresh, opened, before + old))
    if dry_run:
        return texts
    if send is not None:
        for text in texts:
            send(text)
    _store(engine, record.checked_to, end, result.order, held, result.closed, result.open)
    return texts


def _store(
    engine: Engine,
    was: datetime | None,
    end: datetime,
    order: Order | None,
    held: SpikeTrade | None,
    closed: list[SpikeTrade],
    position: SpikeTrade | None,
) -> None:
    values = {
        "checked_to": end,
        "set_at": order and order.set_at,
        "normal": order and order.normal,
        "order_price": order and order.price,
    }
    try:
        with engine.begin() as conn:
            if was is None:
                conn.execute(insert(SpikeCheck).values(id=1, **values))
            else:
                done = conn.execute(
                    update(SpikeCheck).where(SpikeCheck.checked_to == was).values(**values)
                )
                if done.rowcount != 1:
                    return  # another pass went through the same minutes first
            for t in [*closed, *([position] if position else [])]:
                sold = {"sold_at": t.sold_at, "sell_price": t.sell_price, "reached": t.reached}
                if held is not None and t.bought_at == held.bought_at:
                    conn.execute(
                        update(SpikeTradeRow)
                        .where(SpikeTradeRow.bought_at == t.bought_at)
                        .values(**sold)
                    )
                else:
                    conn.execute(
                        insert(SpikeTradeRow).values(
                            bought_at=t.bought_at, buy_price=t.buy_price, target=t.target, **sold
                        )
                    )
    except IntegrityError:
        if was is not None:
            raise
        # Two first passes at once: the other one has stored the same minutes.
