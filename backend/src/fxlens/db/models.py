"""Tables from spec section 6.1.

Every time column is stored in UTC. Types stay portable (no Postgres-only types) so the
tests can also run on SQLite.
"""

from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable constraint names, so Alembic migrations are predictable.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

UtcDateTime = DateTime(timezone=True)
Price = Numeric(12, 6)
Value = Numeric(18, 6)
Pips = Numeric(8, 1)
Amount = Numeric(20, 8)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class EventDefinition(Base):
    __tablename__ = "event_definitions"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3))
    impact: Mapped[str] = mapped_column(String(16))
    release_time_local: Mapped[time] = mapped_column(Time)
    release_tz: Mapped[str] = mapped_column(String(64))
    time_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    time_source: Mapped[str | None] = mapped_column(Text)
    fred_release_id: Mapped[int | None] = mapped_column(Integer)
    fred_series_id: Mapped[str | None] = mapped_column(String(32))
    value_transform: Mapped[str | None] = mapped_column(String(32))  # see domain/transforms.py


class EventOccurrence(Base):
    __tablename__ = "event_occurrences"
    __table_args__ = (UniqueConstraint("event_code", "release_at_utc"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_code: Mapped[str] = mapped_column(ForeignKey("event_definitions.code"))
    release_at_utc: Mapped[datetime] = mapped_column(UtcDateTime)
    actual: Mapped[Decimal | None] = mapped_column(Value)
    forecast: Mapped[Decimal | None] = mapped_column(Value)
    previous: Mapped[Decimal | None] = mapped_column(Value)
    unit: Mapped[str | None] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime)


class ScheduledRelease(Base):
    """Future release dates from FRED and the ONS (spec section 29), replaced on every update.
    Kept apart from event_occurrences, which the alerts, backtests and paper trading read."""

    __tablename__ = "scheduled_releases"

    event_code: Mapped[str] = mapped_column(ForeignKey("event_definitions.code"), primary_key=True)
    release_at_utc: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    source: Mapped[str] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime)


class CalendarSnapshot(Base):
    """Append-only archive of the Forex Factory weekly feed."""

    __tablename__ = "calendar_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime)
    raw_json: Mapped[dict | list] = mapped_column(JSON)


class Candle(Base):
    __tablename__ = "candles"

    instrument: Mapped[str] = mapped_column(String(16), primary_key=True)
    granularity: Mapped[str] = mapped_column(String(8), primary_key=True)
    ts_utc: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)  # candle start time
    o: Mapped[Decimal] = mapped_column(Price)
    h: Mapped[Decimal] = mapped_column(Price)
    l: Mapped[Decimal] = mapped_column(Price)  # noqa: E741
    c: Mapped[Decimal] = mapped_column(Price)
    bid_c: Mapped[Decimal | None] = mapped_column(Price)
    ask_c: Mapped[Decimal | None] = mapped_column(Price)
    volume: Mapped[int] = mapped_column(Integer)  # tick count, not traded size
    complete: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(64))


class NewsItem(Base):
    __tablename__ = "news_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # vendor id
    published_at_utc: Mapped[datetime] = mapped_column(UtcDateTime)
    headline: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(128))
    url: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(32))
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime)


class ReactionMetric(Base):
    __tablename__ = "reaction_metrics"

    occurrence_id: Mapped[int] = mapped_column(ForeignKey("event_occurrences.id"), primary_key=True)
    instrument: Mapped[str] = mapped_column(String(16), primary_key=True)
    pips_t1: Mapped[Decimal | None] = mapped_column(Pips)
    pips_t5: Mapped[Decimal | None] = mapped_column(Pips)
    pips_t15: Mapped[Decimal | None] = mapped_column(Pips)
    pips_t60: Mapped[Decimal | None] = mapped_column(Pips)
    max_up_60: Mapped[Decimal | None] = mapped_column(Pips)
    max_down_60: Mapped[Decimal | None] = mapped_column(Pips)
    range_60: Mapped[Decimal | None] = mapped_column(Pips)
    null_reason: Mapped[str | None] = mapped_column(Text)  # why any metric is NULL
    computed_at: Mapped[datetime] = mapped_column(UtcDateTime)


class IngestRun(Base):
    """One row per successful CLI run, for /api/health."""

    __tablename__ = "ingest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    command: Mapped[str] = mapped_column(String(64), index=True)
    finished_at: Mapped[datetime] = mapped_column(UtcDateTime)
    summary: Mapped[str | None] = mapped_column(Text)


class AlertSent(Base):
    """One row per release time that `fxlens alerts` has sent a message for, so the same
    release is never announced twice. The summary columns are filled once the follow-up
    message about the hour after the release has gone."""

    __tablename__ = "alerts_sent"

    release_at_utc: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(UtcDateTime)
    message: Mapped[str] = mapped_column(Text)
    summary_sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    summary: Mapped[str | None] = mapped_column(Text)


class NewsSentiment(Base):
    """Sentiment of one headline from one model, written by `fxlens compute sentiment`.
    Kept apart from news_items so headlines stay insert-once."""

    __tablename__ = "news_sentiment"

    news_id: Mapped[str] = mapped_column(ForeignKey("news_items.id"), primary_key=True)
    model: Mapped[str] = mapped_column(String(128), primary_key=True)
    label: Mapped[str] = mapped_column(String(16))  # positive, negative or neutral
    score: Mapped[Decimal] = mapped_column(Numeric(5, 4))  # the model's probability, 0 to 1
    computed_at: Mapped[datetime] = mapped_column(UtcDateTime)


class PaperRule(Base):
    """A backtest rule saved for paper trading (spec section 23). Only releases after
    created_at count, so the record is a test on new data. A stopped rule keeps its trades
    and gets no new ones."""

    __tablename__ = "paper_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_code: Mapped[str] = mapped_column(ForeignKey("event_definitions.code"))
    pair: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(8))  # follow or fade
    entry_minutes: Mapped[int] = mapped_column(Integer)
    exit_minutes: Mapped[int] = mapped_column(Integer)
    min_move: Mapped[Decimal] = mapped_column(Pips)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    stopped_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class PaperTrade(Base):
    """What one paper rule did around one release: a trade, or no trade and why. Written
    once by the paper trading pass of `fxlens alerts`; message_sent_at is set when the
    Telegram message has gone (left empty for a release recorded too late to announce)."""

    __tablename__ = "paper_trades"
    __table_args__ = (UniqueConstraint("rule_id", "release_at_utc"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("paper_rules.id"))
    release_at_utc: Mapped[datetime] = mapped_column(UtcDateTime)
    side: Mapped[str | None] = mapped_column(String(8))  # long, short, or None: no trade
    signal: Mapped[Decimal | None] = mapped_column(Pips)
    entry_price: Mapped[Decimal | None] = mapped_column(Price)
    exit_price: Mapped[Decimal | None] = mapped_column(Price)
    gross: Mapped[Decimal | None] = mapped_column(Pips)
    net: Mapped[Decimal | None] = mapped_column(Pips)
    skipped: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(UtcDateTime)
    message_sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class OutlookCall(Base):
    """One week's "dollars or pounds" call (spec section 37), stored once with the figures
    behind it. Only the prices are filled in later: the Bank of England's GBP/USD rate at the
    call, and 4 and 13 weeks after it."""

    __tablename__ = "outlook_calls"

    week: Mapped[date] = mapped_column(Date, primary_key=True)  # its Wednesday
    decided_at: Mapped[datetime] = mapped_column(UtcDateTime)
    view: Mapped[str] = mapped_column(String(8))  # dollars, pounds or neither
    us_month: Mapped[date] = mapped_column(Date)
    us_inflation: Mapped[Decimal] = mapped_column(Value)
    us_jobless: Mapped[Decimal] = mapped_column(Value)
    us_pull: Mapped[Decimal] = mapped_column(Value)
    uk_month: Mapped[date] = mapped_column(Date)
    uk_inflation: Mapped[Decimal] = mapped_column(Value)
    uk_jobless: Mapped[Decimal] = mapped_column(Value)
    uk_pull: Mapped[Decimal] = mapped_column(Value)
    price: Mapped[Decimal | None] = mapped_column(Price)
    price_4w: Mapped[Decimal | None] = mapped_column(Price)
    price_13w: Mapped[Decimal | None] = mapped_column(Price)


class PriceAlert(Base):
    """A price to watch for (spec section 38). Either `price` is set (a level, done after one
    message) or `percent` and `window_minutes` are (a fast move, which stays on)."""

    __tablename__ = "price_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market: Mapped[str] = mapped_column(String(16))
    direction: Mapped[str] = mapped_column(String(8))  # up, down, or either (moves only)
    price: Mapped[Decimal | None] = mapped_column(Price)
    percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    window_minutes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    last_hit_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # when the price was there
    last_price: Mapped[Decimal | None] = mapped_column(Price)
    last_sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class SpikeCheck(Base):
    """How far the pretend spike trades have been worked out, and the order waiting now (spec
    section 39). One row."""

    __tablename__ = "spike_check"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    checked_to: Mapped[datetime] = mapped_column(UtcDateTime)
    set_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    normal: Mapped[Decimal | None] = mapped_column(Price)
    order_price: Mapped[Decimal | None] = mapped_column(Price)


class SpikeTradeRow(Base):
    """One pretend trade on a Coinbase price spike. sold_at is empty while it is open."""

    __tablename__ = "spike_trades"

    bought_at: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)
    buy_price: Mapped[Decimal] = mapped_column(Price)
    target: Mapped[Decimal] = mapped_column(Price)
    sold_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    sell_price: Mapped[Decimal | None] = mapped_column(Price)
    reached: Mapped[bool | None] = mapped_column(Boolean)


class CoinbaseMove(Base):
    """USDC bought or sold for pounds in Eddy's own Coinbase exports, or moved in or out
    another way (spec section 40). Nothing else in an export is stored."""

    __tablename__ = "coinbase_moves"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)  # same row, same key
    at_utc: Mapped[datetime] = mapped_column(UtcDateTime)
    kind: Mapped[str] = mapped_column(String(8))  # buy, sell, in or out
    usdc: Mapped[Decimal] = mapped_column(Amount)
    gbp: Mapped[Decimal | None] = mapped_column(Amount)  # paid or received, after the fee
    fee: Mapped[Decimal | None] = mapped_column(Amount)
    source: Mapped[str] = mapped_column(String(16))  # history or pro
    imported_at: Mapped[datetime] = mapped_column(UtcDateTime)
    gbp_usd: Mapped[Decimal | None] = mapped_column(Price)  # the market's rate at that moment
    priced_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # when it was looked up
