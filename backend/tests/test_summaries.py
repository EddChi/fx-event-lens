"""Post-release summaries: which releases are due, the message text, send-once, CLI."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
import responses
from sqlalchemy import insert, select

from fxlens.db.models import AlertSent, CalendarSnapshot, EventOccurrence, ReactionMetric
from fxlens.domain.reactions import Bar
from fxlens.seed import run_seed
from fxlens.sources.oanda import OandaClient
from fxlens.summaries import due_summaries, oanda_bars, summarise

T = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)  # US CPI
NOW = T + timedelta(minutes=62)
FEED = [
    {"title": "CPI m/m", "country": "USD", "date": "2026-12-10T08:30:00-05:00",
     "impact": "High", "forecast": "0.3%", "previous": "0.3%"},
    {"title": "Core CPI m/m", "country": "USD", "date": "2026-12-10T08:30:00-05:00",
     "impact": "High", "forecast": "0.3%", "previous": "0.2%"},
]  # fmt: skip


def cpi_bars(start: datetime, end: datetime) -> list[Bar]:
    """Made-up candles shaped like 10 Dec 2026: flat at 1.30240 before, a +19.3 pip wick in
    the release minute that closes -9.1, then a slide to -43.7 by T+60."""
    base = D("1.30240")
    bars = []
    t = start
    while t < end:
        minute = int((t - T).total_seconds() // 60)
        if minute < 0:
            c = base
        elif minute == 0:
            c = base - D("0.00091")
        else:
            c = base - D("0.00091") - (D("0.00346") * minute / 59).quantize(D("0.00001"))
        h = base + D("0.00193") if minute == 0 else max(c, base if minute < 0 else c)
        bars.append(Bar(t, h, c, c))
        t += timedelta(minutes=1)
    return bars


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(
            insert(CalendarSnapshot).values(fetched_at=T - timedelta(days=2), raw_json=FEED)
        )
        conn.execute(
            insert(AlertSent).values(
                release_at_utc=T, sent_at=T - timedelta(minutes=15), message="alert"
            )
        )
        for i, t60 in enumerate([10, -30, 50, 40]):
            occ = conn.execute(
                insert(EventOccurrence)
                .values(
                    event_code="US_CPI",
                    release_at_utc=datetime(2026, 7 + i, 14, 12, 30, tzinfo=UTC),
                    source="fred",
                    fetched_at=T,
                )
                .returning(EventOccurrence.id)
            ).scalar_one()
            conn.execute(
                insert(ReactionMetric).values(
                    occurrence_id=occ, instrument="GBP_USD", pips_t60=D(t60), computed_at=T
                )
            )
    return engine  # fmt: skip


def test_due_only_after_the_hour_and_within_six_hours(db):
    with db.connect() as conn:
        assert due_summaries(conn, T + timedelta(minutes=61)) == []
        assert due_summaries(conn, NOW) == [T]
        assert due_summaries(conn, T + timedelta(hours=6, minutes=1)) == []


def test_message_text(db):
    sent = []
    [text] = summarise(db, sent.append, cpi_bars, NOW)
    assert sent == [text]
    # checked by hand: baseline is the close of the 13:29 candle, the 60 min value the
    # close of the 14:29 candle, past sizes 10, 30, 40, 50 have median 35 and 3 below 43.7
    assert text == "\n".join(
        [
            "After the release: 13:30 UK time, Thu 10 Dec",
            "USD CPI m/m",
            "USD Core CPI m/m",
            "",
            "GBP/USD from 1.30240 just before, in pips:",
            "after 1 min -9.1, after 5 min -11.4",
            "after 15 min -17.3, after 60 min -43.7",
            "60 min range 63.0 (high +19.3, low -43.7)",
            "First move -9.1 after 1 min: kept going by 60 min",
            "",
            "CPI (headline and core), 4 past releases: median size after 60 min 35.0 pips. "
            "This one was bigger than 3 of them.",
        ]
    )


def test_sent_once_and_recorded(db):
    sent = []
    summarise(db, sent.append, cpi_bars, NOW)
    assert summarise(db, sent.append, cpi_bars, NOW + timedelta(minutes=1)) == []
    assert len(sent) == 1
    with db.connect() as conn:
        row = conn.execute(select(AlertSent)).one()
    assert row.summary == sent[0]
    assert row.summary_sent_at is not None


def test_failed_send_records_nothing(db):
    def broken(text):
        raise RuntimeError("telegram down")

    with pytest.raises(RuntimeError):
        summarise(db, broken, cpi_bars, NOW)
    with db.connect() as conn:
        assert due_summaries(conn, NOW) == [T]


def test_dry_run_records_nothing(db):
    assert len(summarise(db, None, cpi_bars, NOW)) == 1
    with db.connect() as conn:
        assert due_summaries(conn, NOW) == [T]


def test_no_candles_yet_waits_for_the_next_pass(db):
    assert summarise(db, [].append, lambda start, end: [], NOW) == []
    with db.connect() as conn:
        assert due_summaries(conn, NOW) == [T]


def test_quiet_first_minute_and_missing_baseline(db):
    def quiet(start, end):
        return [
            Bar(b.ts, b.c, b.c, b.c if b.ts != T else D("1.30220")) for b in cpi_bars(start, end)
        ]

    [text] = summarise(db, None, quiet, NOW)
    assert "First move: under 5 pips after 1 min, so no clear first move" in text

    def after_only(start, end):
        return [b for b in cpi_bars(start, end) if b.ts >= T]

    [text] = summarise(db, None, after_only, NOW)
    assert "No GBP/USD price just before the release" in text
    assert "after 1 min" not in text


@responses.activate
def test_oanda_bars_keeps_complete_candles_only():
    def candle(ts, complete):
        mid = {"o": "1.3", "h": "1.31", "l": "1.29", "c": "1.30"}
        return {"time": ts, "mid": mid, "volume": 5, "complete": complete}

    candles = [
        candle("2026-12-10T14:28:00.000000000Z", True),
        candle("2026-12-10T14:29:00.000000000Z", False),  # still forming
    ]
    responses.get("https://oanda.test/v3/instruments/GBP_USD/candles", json={"candles": candles})
    fetch = oanda_bars(OandaClient("https://oanda.test", "token"))
    bars = fetch(T - timedelta(minutes=10), T + timedelta(minutes=60))
    assert [b.ts for b in bars] == [datetime(2026, 12, 10, 14, 28, tzinfo=UTC)]
    assert bars[0].h == D("1.31")
    assert responses.calls[0].request.params["granularity"] == "M1"
