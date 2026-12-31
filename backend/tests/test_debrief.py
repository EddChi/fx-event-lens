"""A release's page is ready when its Telegram summary arrives (spec section 40)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
import requests
import responses
from sqlalchemy import func, insert, select

from fxlens.db.models import (
    AlertSent,
    CalendarSnapshot,
    Candle,
    EventOccurrence,
    ReactionMetric,
    ScheduledRelease,
)
from fxlens.debrief import oanda_prepare, prepare_release
from fxlens.domain.reactions import Bar
from fxlens.seed import run_seed
from fxlens.sources.oanda import OandaClient, format_oanda_time
from fxlens.summaries import summarise
from fxlens.timed_alerts import run_pass

CPI = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
FOMC = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)  # in the seeds
LATER = timedelta(minutes=62)
SITE = "https://site.example"
URL = "https://oanda.test/v3/instruments/{}/candles"


def line(title, currency, at, forecast=""):
    return {"title": title, "country": currency, "date": at.isoformat(), "impact": "High",
            "forecast": forecast, "previous": ""}  # fmt: skip


FEED = [
    line("CPI m/m", "USD", CPI, "0.3%"),
    line("Core CPI m/m", "USD", CPI, "0.2%"),
    line("Federal Funds Rate", "USD", FOMC, "3.75%"),
]


def oanda(at, last_complete=True):
    """Candles from 31 minutes before to 61 after: 1.3 before, then 1 pip lower each minute."""

    def candle(i):
        price = f"{1.3 - 0.0001 * max(i + 1, 0):.5f}"
        sides = {side: dict.fromkeys("ohlc", price) for side in ("mid", "bid", "ask")}
        done = last_complete or i < 61
        return {"time": format_oanda_time(at + timedelta(minutes=i)), "volume": 1,
                "complete": done, **sides}  # fmt: skip

    return {"candles": [candle(i) for i in range(-31, 62)]}


def client():
    return OandaClient("https://oanda.test", "token")


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(insert(CalendarSnapshot).values(fetched_at=FOMC, raw_json=FEED))
    return engine


def official(db, at=CPI):
    with db.begin() as conn:
        conn.execute(
            insert(ScheduledRelease).values(
                event_code="US_CPI", release_at_utc=at, source="fred", fetched_at=FOMC
            )
        )


def releases(db, code):
    with db.connect() as conn:
        return conn.execute(
            select(EventOccurrence.__table__).where(EventOccurrence.event_code == code)
        ).all()


@responses.activate
def test_a_release_not_stored_yet_is_added_with_its_forecast_prices_and_reaction(db):
    official(db)
    for pair in ("GBP_USD", "EUR_USD"):
        responses.get(URL.format(pair), json=oanda(CPI, last_complete=False))
    prepare_release(db, client(), CPI, CPI + LATER)
    prepare_release(db, client(), CPI, CPI + LATER)  # a second time changes nothing
    [cpi] = releases(db, "US_CPI")
    assert (cpi.forecast, cpi.actual, cpi.unit, cpi.source) == (D("0.3"), None, "% m/m", "fred")
    with db.connect() as conn:
        moves = conn.execute(
            select(ReactionMetric.instrument, ReactionMetric.pips_t1, ReactionMetric.pips_t60)
            .where(ReactionMetric.occurrence_id == cpi.id)
            .order_by(ReactionMetric.instrument)
        ).all()
        stored = conn.scalar(select(func.count()).select_from(Candle))
    assert [tuple(m) for m in moves] == [
        ("EUR_USD", D("-1.0"), D("-60.0")),
        ("GBP_USD", D("-1.0"), D("-60.0")),
    ]
    assert stored == 2 * 92  # not the minute that was still running


@responses.activate
@pytest.mark.parametrize("official_at", [None, CPI + timedelta(days=1)])
def test_a_time_the_official_calendar_does_not_have_is_left_to_the_update(db, official_at):
    if official_at:
        official(db, official_at)
    prepare_release(db, client(), CPI, CPI + LATER)  # any call to OANDA would fail here
    assert releases(db, "US_CPI") == []


@responses.activate
def test_a_seeded_release_is_kept_and_gets_its_forecast(db):
    for pair in ("GBP_USD", "EUR_USD"):
        responses.get(URL.format(pair), json=oanda(FOMC))
    before = releases(db, "US_FOMC")
    prepare_release(db, client(), FOMC, FOMC + LATER)
    after = releases(db, "US_FOMC")
    assert len(after) == len(before)
    assert [r.forecast for r in after if r.forecast is not None] == [D("3.75")]


def bars(start, end):
    n = int((end - start).total_seconds() // 60)
    return [Bar(start + timedelta(minutes=i), D("1.3"), D("1.3"), D("1.3")) for i in range(n)]


def alerted(db):
    official(db)
    with db.begin() as conn:
        conn.execute(insert(AlertSent).values(release_at_utc=CPI, sent_at=CPI, message="alert"))


@responses.activate
def test_the_summary_ends_with_a_link_to_the_page(db):
    alerted(db)
    for pair in ("GBP_USD", "EUR_USD"):
        responses.get(URL.format(pair), json=oanda(CPI))
    prepare = oanda_prepare(db, client())
    [text] = summarise(db, [].append, bars, CPI + LATER, prepare, SITE)
    [cpi] = releases(db, "US_CPI")
    assert text.endswith(f"\n\nDebrief: {SITE}/occurrences/{cpi.id}")


def test_a_dry_run_stores_nothing_and_no_address_means_no_link(db):
    alerted(db)

    def prepare(_at, _now):
        raise AssertionError("a dry run must not write")

    [text] = summarise(db, None, bars, CPI + LATER, prepare, SITE)
    assert "Debrief" not in text  # not stored, so there is no page yet
    with db.begin() as conn:
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_CPI", release_at_utc=CPI, source="fred", fetched_at=CPI
            )
        )
    [text] = summarise(db, None, bars, CPI + LATER)
    assert "Debrief" not in text


def test_the_message_still_goes_out_when_the_prices_cannot_be_stored(db):
    alerted(db)

    def broken(_at, _now):
        raise requests.ConnectionError("https://secret.example")

    sent = []
    now = CPI + LATER
    quiet = lambda *_: []  # noqa: E731
    result = run_pass(db, sent.append, lambda: "[]", bars, quiet, quiet, now, broken, SITE)
    assert result.summaries == 1 and sent[0].startswith("After the release")
    assert "debrief: ConnectionError" in result.errors  # named, without the address
