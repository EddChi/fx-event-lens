"""Price alerts: a Telegram message when a price reaches a level or moves fast (section 38).

Alerts are saved on the Price alerts page. `fxlens alerts check` and `watch`, and the online
timer, run a pass (`run_price_alerts`). It asks for the minutes since the alert was saved,
at most LOOKBACK back, and only for markets that have an alert waiting.

A level goes off once and is then done. A move alert stays on: after a message it starts
again from the prices after that message, so one jump gives one message.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, delete, insert, or_, select, update
from sqlalchemy.engine import Connection

from fxlens.db.models import PriceAlert
from fxlens.domain.price_alerts import Hit, Level, Move, PriceBar, first_hit
from fxlens.sources.coinbase import CoinbaseClient
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_candles

UK = ZoneInfo("Europe/London")
MARKETS = {  # code: name in messages
    "USDC-GBP": "USDC-GBP on Coinbase",
    "GBP_USD": "GBP/USD",
}
WINDOWS = (15, 60, 240)  # minutes a move alert can look over
MIN_PERCENT = Decimal("0.1")  # below this, ordinary noise would send messages all day
MAX_PERCENT = Decimal("20")
MAX_ALERTS = 20
LOOKBACK = timedelta(minutes=290)  # the longest window plus 50 minutes; Coinbase allows 300

FetchMinutes = Callable[[str, datetime, datetime], list[PriceBar]]


@dataclass(frozen=True)
class SavedAlert:
    id: int
    market: str
    rule: Level | Move
    created_at: datetime
    last_hit_at: datetime | None
    last_price: Decimal | None
    last_sent_at: datetime | None

    @property
    def done(self) -> bool:
        return isinstance(self.rule, Level) and self.last_sent_at is not None


def _utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo:
        return value
    return value.replace(tzinfo=UTC)  # SQLite drops the zone


def _saved(row: Any) -> SavedAlert:
    rule = (
        Level(row.direction, row.price)
        if row.price is not None
        else Move(row.direction, row.percent, row.window_minutes)
    )
    created = _utc(row.created_at)
    assert created is not None
    return SavedAlert(
        row.id,
        row.market,
        rule,
        created,
        _utc(row.last_hit_at),
        row.last_price,
        _utc(row.last_sent_at),
    )


def list_alerts(conn: Connection, waiting_only: bool = False) -> list[SavedAlert]:
    """Newest first."""
    query = select(*PriceAlert.__table__.c).order_by(PriceAlert.id.desc())
    if waiting_only:  # a level is done once sent
        query = query.where(or_(PriceAlert.price.is_(None), PriceAlert.last_sent_at.is_(None)))
    return [_saved(row) for row in conn.execute(query)]


def add_alert(engine: Engine, market: str, rule: Level | Move, now: datetime) -> SavedAlert:
    """Save an alert. Raises ValueError when it is not one the checks can handle."""
    if market not in MARKETS:
        raise ValueError(f"market must be one of {', '.join(MARKETS)}")
    if isinstance(rule, Move):
        if rule.minutes not in WINDOWS:
            raise ValueError(f"the time must be one of {', '.join(map(str, WINDOWS))} minutes")
        if not MIN_PERCENT <= rule.percent <= MAX_PERCENT:
            raise ValueError(f"the move must be from {MIN_PERCENT}% to {MAX_PERCENT}%")
        values = {"percent": rule.percent, "window_minutes": rule.minutes}
    else:
        values = {"price": rule.price}
    with engine.begin() as conn:
        if len(list_alerts(conn, waiting_only=True)) >= MAX_ALERTS:
            raise ValueError(f"{MAX_ALERTS} alerts are already waiting. Delete one first.")
        new_id = conn.execute(
            insert(PriceAlert)
            .values(market=market, direction=rule.direction, created_at=now, **values)
            .returning(PriceAlert.id)
        ).scalar_one()
        row = conn.execute(select(*PriceAlert.__table__.c).where(PriceAlert.id == new_id)).one()
        return _saved(row)


def delete_alert(engine: Engine, alert_id: int) -> bool:
    with engine.begin() as conn:
        return conn.execute(delete(PriceAlert).where(PriceAlert.id == alert_id)).rowcount > 0


def market_minutes(coinbase: CoinbaseClient, oanda: OandaClient | None) -> FetchMinutes:
    """Minutes from the market's own source. The one still running is included."""

    def fetch(market: str, start: datetime, end: datetime) -> list[PriceBar]:
        if market == "USDC-GBP":
            return coinbase.minutes(market, start, end)
        if oanda is None:
            raise RuntimeError("GBP/USD price alerts need OANDA_API_TOKEN")
        rows = parse_candles(oanda.fetch(CandleRequest(market, "M1", start, end)), market, "M1")
        return [PriceBar(r["ts_utc"], r["o"], r["h"], r["l"], r["c"]) for r in rows]

    return fetch


def _plain(value: Decimal) -> str:
    """At least 4 decimals, more only when they say something."""
    text = f"{value:.6f}".rstrip("0")
    whole, _, decimals = text.partition(".")
    return f"{whole}.{decimals:0<4}"


def compose(alert: SavedAlert, hit: Hit, latest: PriceBar) -> str:
    rule = alert.rule
    if isinstance(rule, Level):
        verb = "rose to" if rule.direction == "up" else "fell to"
        what = f"{verb} {_plain(rule.price)}"
    else:
        assert hit.start is not None
        change = abs(hit.price / hit.start - 1) * 100
        verb = "rose" if hit.price > hit.start else "fell"
        what = (
            f"{verb} {change:.2f}% within {rule.minutes} min, "
            f"from {_plain(hit.start)} to {_plain(hit.price)}"
        )
    seen, last = hit.ts.astimezone(UK), latest.ts.astimezone(UK)
    lines = [
        f"Price alert: {MARKETS[alert.market]} {what}",
        "",
        f"When: {seen:%H:%M} UK time, {seen:%a} {seen.day} {seen:%b}",
        f"Latest price: {_plain(latest.close)} at {last:%H:%M}",
    ]
    if isinstance(rule, Level):
        lines += ["", "This alert is now done."]
    return "\n".join(lines)


def _next_minute(moment: datetime) -> datetime:
    """The first minute that starts at or after a moment: an earlier one holds older prices."""
    whole = moment.replace(second=0, microsecond=0)
    return whole if whole == moment else whole + timedelta(minutes=1)


def run_price_alerts(
    engine: Engine, send: Callable[[str], None] | None, fetch: FetchMinutes, now: datetime
) -> list[str]:
    """One pass. Sends (or, with send=None, only returns) a message for each alert that went
    off. If one market cannot be read, the other is still checked before the error is raised.
    """
    with engine.connect() as conn:
        waiting = list_alerts(conn, waiting_only=True)
    by_market: dict[str, list[tuple[SavedAlert, datetime]]] = {}
    for alert in waiting:
        since = _next_minute(max(alert.created_at, alert.last_sent_at or alert.created_at))
        if since + timedelta(minutes=1) <= now:  # at least one whole minute to look at
            by_market.setdefault(alert.market, []).append((alert, since))
    messages: list[str] = []
    failed: Exception | None = None
    for market, alerts in by_market.items():
        oldest = _next_minute(now - LOOKBACK)
        try:
            bars = fetch(market, max(oldest, min(since for _, since in alerts)), now)
        except Exception as err:
            failed = err
            continue
        for alert, since in alerts:
            hit = first_hit(alert.rule, [b for b in bars if b.ts >= since])
            if hit is None:
                continue
            text = compose(alert, hit, bars[-1])
            if send is not None:
                send(text)  # raises on failure, so nothing is recorded and the next pass retries
                with engine.begin() as conn:
                    conn.execute(
                        update(PriceAlert)
                        .where(PriceAlert.id == alert.id)
                        .values(last_hit_at=hit.ts, last_price=hit.price, last_sent_at=now)
                    )
            messages.append(text)
    if failed is not None:
        raise failed
    return messages
