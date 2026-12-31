"""Post-release summaries: a Telegram message about the hour after each alerted release.

`fxlens alerts check` and `watch` send one per release time that got an alert, about
62 minutes after it: the M1 candle stamped T+59 ends at T+60, and OANDA needs a moment to
mark it complete. The message gives the GBP/USD move after 1, 5, 15 and 60 minutes, the
60 minute range, whether the first move held (spec section 17), and how the 60 minute move
compares with past releases of the same event.

Prices come straight from OANDA (70 candles, one request). `prepare` (debrief.py) runs just
before a message is written and stores the release's prices, so that its page is ready when
the message arrives. With a site address the message ends with a link to that page. A release that
was never alerted gets no summary, and one older than GIVE_UP is skipped so that a machine
that was off for a day does not send a pile of stale messages.
"""

import statistics
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select, update
from sqlalchemy.engine import Connection

from fxlens.db.models import AlertSent, EventDefinition, EventOccurrence, ReactionMetric
from fxlens.debrief import Prepare
from fxlens.domain.follow_through import LABEL, follow_through
from fxlens.domain.reactions import WINDOW, Bar, Reaction, reaction_metrics
from fxlens.recent import RECENT_FROM
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_candles
from fxlens.upcoming import Upcoming, upcoming_events

UK = ZoneInfo("Europe/London")
INSTRUMENT = "GBP_USD"
CURRENCIES = {"USD", "GBP"}  # same as the alerts
IMPACTS = {"high"}
DELAY = WINDOW + timedelta(minutes=2)
GIVE_UP = timedelta(hours=6)
LOOKBACK = timedelta(minutes=10)

FetchBars = Callable[[datetime, datetime], list[Bar]]


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def oanda_bars(client: OandaClient, instrument: str = INSTRUMENT) -> FetchBars:
    """Complete M1 mid candles from OANDA for [start, end)."""

    def fetch(start: datetime, end: datetime) -> list[Bar]:
        payload = client.fetch(CandleRequest(instrument, "M1", start, end))
        rows = parse_candles(payload, instrument, "M1")
        return [Bar(r["ts_utc"], r["h"], r["l"], r["c"]) for r in rows if r["complete"]]

    return fetch


def due_summaries(conn: Connection, now: datetime) -> list[datetime]:
    """Alerted release times whose hour has finished and that have no summary yet."""
    rows = conn.scalars(
        select(AlertSent.release_at_utc)
        .where(
            AlertSent.summary_sent_at.is_(None),
            AlertSent.release_at_utc <= now - DELAY,
            AlertSent.release_at_utc >= now - GIVE_UP,
        )
        .order_by(AlertSent.release_at_utc)
    )
    return [_utc(t) for t in rows]


def past_t60(conn: Connection, event_code: str, before: datetime) -> list[Decimal]:
    """60 minute moves of earlier releases of an event, for GBP/USD."""
    return list(
        conn.scalars(
            select(ReactionMetric.pips_t60)
            .join(EventOccurrence, EventOccurrence.id == ReactionMetric.occurrence_id)
            .where(
                EventOccurrence.event_code == event_code,
                EventOccurrence.release_at_utc >= RECENT_FROM,
                EventOccurrence.release_at_utc < before,
                ReactionMetric.instrument == INSTRUMENT,
                ReactionMetric.pips_t60.is_not(None),
            )
        )
    )


def _signed(value: Decimal | None) -> str:
    return "-" if value is None else f"{value:+.1f}"


def _links(events: list[Upcoming], names: dict[str, str], site_url: str | None) -> list[str]:
    """A link to the page of each tracked release, named when there are several."""
    pages = {e.occurrence_id: e.event_code for e in events if e.occurrence_id and e.event_code}
    if not site_url or not pages:
        return []
    return [""] + [
        f"Debrief{f' of {names[code]}' if len(pages) > 1 else ''}: {site_url}/occurrences/{page}"
        for page, code in pages.items()
    ]


def compose_summary(
    conn: Connection, release_at: datetime, r: Reaction, site_url: str | None = None
) -> str:
    local = release_at.astimezone(UK)
    events = upcoming_events(
        conn, release_at, release_at + timedelta(minutes=1), CURRENCIES, IMPACTS
    )
    lines = [f"After the release: {local:%H:%M} UK time, {local:%a} {local.day} {local:%b}"]
    lines += [f"{e.currency} {e.title}" for e in events]
    lines.append("")
    names = dict(conn.execute(select(EventDefinition.code, EventDefinition.name)).all())

    if r.baseline is None:
        lines.append(f"No GBP/USD price just before the release ({r.null_reason}).")
        return "\n".join(lines)

    lines += [
        f"GBP/USD from {r.baseline:.5f} just before, in pips:",
        f"after 1 min {_signed(r.pips_t1)}, after 5 min {_signed(r.pips_t5)}",
        f"after 15 min {_signed(r.pips_t15)}, after 60 min {_signed(r.pips_t60)}",
    ]
    if r.range_60 is not None:
        lines.append(
            f"60 min range {r.range_60:.1f} (high {_signed(r.max_up_60)}, "
            f"low {_signed(r.max_down_60)})"
        )
    outcome = follow_through(r.pips_t1, r.pips_t60)
    if outcome == "unclear":
        lines.append("First move: under 5 pips after 1 min, so no clear first move")
    elif outcome is not None:
        lines.append(f"First move {_signed(r.pips_t1)} after 1 min: {LABEL[outcome]} by 60 min")
    if r.null_reason:
        lines.append(f"Missing: {r.null_reason}")

    if r.pips_t60 is not None:
        size = abs(r.pips_t60)
        for code in dict.fromkeys(e.event_code for e in events if e.event_code):
            past = [abs(v) for v in past_t60(conn, code, release_at)]
            if not past:
                continue
            median = statistics.median(past)
            smaller = sum(1 for v in past if v < size)
            lines += [
                "",
                f"{names.get(code, code)}, {len(past)} past releases: median size after "
                f"60 min {median:.1f} pips. This one was bigger than {smaller} of them.",
            ]
    lines += _links(events, names, site_url)
    return "\n".join(lines)


def summarise(
    engine: Engine,
    send: Callable[[str], None] | None,
    fetch_bars: FetchBars,
    now: datetime,
    prepare: Prepare | None = None,
    site_url: str | None = None,
) -> list[str]:
    """One pass. Sends (or, with send=None, only returns) each due summary.

    A release with no candles from OANDA yet is left for the next pass. A send that fails
    raises, so nothing is recorded and the next pass retries. `prepare` must deal with its own
    errors: a page that is not ready is no reason to hold back the message.
    """
    with engine.connect() as conn:
        due = due_summaries(conn, now)
    texts = []
    for release_at in due:
        bars = fetch_bars(release_at - LOOKBACK, release_at + WINDOW)
        if not bars:
            continue
        reaction = reaction_metrics(bars, release_at)
        if prepare is not None and send is not None:
            prepare(release_at, now)
        with engine.connect() as conn:
            text = compose_summary(conn, release_at, reaction, site_url)
        if send is not None:
            send(text)
            with engine.begin() as conn:
                conn.execute(
                    update(AlertSent)
                    .where(AlertSent.release_at_utc == release_at)
                    .values(summary_sent_at=now, summary=text)
                )
        texts.append(text)
    return texts
