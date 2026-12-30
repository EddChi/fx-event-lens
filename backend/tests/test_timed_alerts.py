"""The online alerts pass and its address (spec section 28)."""

import importlib
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
import requests
import responses
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, text
from typer.testing import CliRunner

from fxlens.api.app import create_app, get_now
from fxlens.cli import app as cli
from fxlens.db.models import AlertSent, CalendarSnapshot, IngestRun, PaperTrade
from fxlens.db.runs import record_run
from fxlens.domain.backtest import Quote, Rule
from fxlens.domain.price_alerts import Level, PriceBar
from fxlens.domain.reactions import Bar
from fxlens.paper import add_rule
from fxlens.price_alerts import add_alert
from fxlens.seed import run_seed
from fxlens.sources.telegram import TelegramError
from fxlens.spikes import START, load_record
from fxlens.timed_alerts import CALENDAR, COMMAND, LOCK, last_run, refresh_calendar, run_pass

T = datetime(2026, 12, 16, 13, 30, tzinfo=UTC)
BEFORE = T - timedelta(minutes=15)
AFTER = T + timedelta(minutes=65)
FEED = [
    {"title": "CPI m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00",
     "impact": "High", "forecast": "0.3%", "previous": "0.2%"},
]  # fmt: skip
PRICE = D("1.30000")


def bars(start, end):
    return [Bar(start + timedelta(minutes=i), PRICE, PRICE, PRICE) for i in range(70)]


def quotes(_pair, start, end):
    minutes = int((end - start).total_seconds() // 60)
    return [
        Quote(start + timedelta(minutes=i), PRICE, PRICE, PRICE + D("0.0001"))
        for i in range(minutes)
    ]


def minutes(_market, start, _end):
    return [PriceBar(start, PRICE, PRICE, PRICE, PRICE)]


def no_fetch():
    raise AssertionError("the calendar was fresh")


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(
            insert(CalendarSnapshot).values(fetched_at=T - timedelta(hours=3), raw_json=FEED)
        )
    add_rule(engine, "US_CPI", "GBP_USD", Rule(0, 60, "buy_usd", D(0)), T - timedelta(days=1))
    return engine


def go(db, send, now, fetch=no_fetch):
    return run_pass(db, send, fetch, bars, quotes, minutes, now)


def test_live_passes_send_each_message_once(db):
    sent = []
    first = go(db, sent.append, BEFORE)
    assert (first.alerts, first.summaries, first.paper, first.errors) == (1, 0, 0, [])
    assert go(db, sent.append, BEFORE + timedelta(minutes=5)).alerts == 0
    later = go(db, sent.append, AFTER)
    assert (later.alerts, later.summaries, later.paper) == (0, 1, 1)
    assert go(db, sent.append, AFTER + timedelta(minutes=5)).paper == 0
    assert [m.split(":")[0] for m in sent] == ["In 15 min", "After the release", "Paper trading"]


def test_silent_passes_record_the_same_without_sending(db):
    assert go(db, None, BEFORE).alerts == 1
    result = go(db, None, AFTER)
    assert (result.summaries, result.paper) == (1, 1)
    with db.connect() as conn:
        row = conn.execute(select(AlertSent.message, AlertSent.summary)).one()
        assert row.message.startswith("In 15 min") and row.summary
        assert conn.scalar(select(func.count()).select_from(PaperTrade)) == 1
        runs = conn.scalars(select(IngestRun.summary).where(IngestRun.command == COMMAND)).all()
    assert runs == ["silent"]  # one row however many passes
    sent = []
    assert go(db, sent.append, AFTER + timedelta(minutes=5)).paper == 0
    assert sent == []  # going live does not repeat what silent mode recorded


def test_a_call_slightly_before_the_quarter_still_alerts(db):
    assert go(db, None, BEFORE - timedelta(seconds=2)).alerts == 1


def test_one_failing_part_does_not_stop_the_others(db):
    def broken(_start, _end):
        raise requests.ConnectionError("https://secret.example")

    go(db, None, BEFORE)
    result = run_pass(db, None, no_fetch, broken, quotes, minutes, AFTER)
    assert result.errors == ["summaries: ConnectionError"]  # no address in it
    assert result.paper == 1
    assert last_run(db, COMMAND) == BEFORE  # a failed pass does not count as working


def test_pretend_spike_trades_are_recorded_in_silent_mode_too(db):
    def spike(_market, start, end):
        times = [start + timedelta(minutes=i) for i in range(int((end - start).seconds / 60))]
        hit = START + timedelta(hours=1)
        return [PriceBar(t, D(1), D(1), D("0.99") if t == hit else D(1), D(1)) for t in times]

    result = run_pass(db, None, lambda: "[]", bars, quotes, spike, START + timedelta(hours=2))
    assert result.spikes == 1
    with db.connect() as conn:
        assert len(load_record(conn).trades) == 1


def test_price_alerts_wait_for_live_mode(db):
    add_alert(db, "USDC-GBP", Level("up", D("1.2")), BEFORE - timedelta(minutes=10))
    assert go(db, None, BEFORE).prices == 0  # silent mode must not use it up
    sent = []
    assert go(db, sent.append, BEFORE + timedelta(minutes=5)).prices == 1
    assert sent[-1].startswith("Price alert: USDC-GBP on Coinbase rose to 1.2000")


def test_a_failed_send_is_tried_again(db):
    def down(_text):
        raise TelegramError("sendMessage: HTTP 502")

    assert go(db, down, BEFORE).errors == ["alerts: sendMessage: HTTP 502"]
    sent = []
    assert go(db, sent.append, BEFORE + timedelta(minutes=5)).alerts == 1
    assert sent[0].startswith("In 10 min")


def test_the_calendar_is_fetched_when_old_and_not_too_often(db):
    calls = []

    def fetch():
        calls.append(1)
        return json.dumps(FEED)

    def blocked():
        calls.append(1)
        return "<html>Request Denied</html>"

    old = T + timedelta(hours=4)  # the snapshot is 7 hours old
    assert refresh_calendar(db, blocked, old) == "calendar refresh failed: FeedBlocked"
    assert refresh_calendar(db, blocked, old + timedelta(minutes=25)) is None
    assert len(calls) == 1
    again = old + timedelta(minutes=30)
    assert refresh_calendar(db, fetch, again) == "calendar refreshed: 1 events"
    # The feed had not changed, so no new snapshot, but the fetch still counts as fresh.
    assert refresh_calendar(db, fetch, again + timedelta(hours=5)) is None
    assert len(calls) == 2


def test_a_calendar_a_day_old_is_an_error(db):
    def blocked():
        return "<html>Request Denied</html>"

    assert go(db, None, T + timedelta(hours=20), blocked).errors == []
    late = go(db, None, T + timedelta(hours=22), blocked)
    assert late.errors == ["calendar: no successful fetch in the last 24 hours"]


def test_a_scheduled_update_counts_as_a_calendar_fetch(db):
    record_run(db, CALENDAR, "", T + timedelta(hours=3))
    assert refresh_calendar(db, no_fetch, T + timedelta(hours=8)) is None


@pytest.mark.skipif("TEST_DATABASE_URL" not in os.environ, reason="needs PostgreSQL")
def test_overlapping_calls_do_not_both_work(db):
    with db.begin() as conn:
        conn.execute(text("select pg_advisory_xact_lock(:n)"), {"n": LOCK})
        result = go(db, None, BEFORE)
        assert result.busy and result.alerts == 0
    assert go(db, None, BEFORE).alerts == 1


# The address


@pytest.fixture
def client(db, monkeypatch):
    for name, value in {
        "FXLENS_API_KEY": "key-1",
        "OANDA_API_TOKEN": "o",
        "OANDA_API_URL": "https://oanda.example",
        "TELEGRAM_BOT_TOKEN": "1:T",
        "TELEGRAM_CHAT_ID": "42",
    }.items():
        monkeypatch.setenv(name, value)
    sys.modules.pop("fxlens.api.hosted", None)
    hosted = importlib.import_module("fxlens.api.hosted")
    app = create_app(db, api_key="key-1")
    hosted.add_jobs(app)
    app.dependency_overrides[get_now] = lambda: BEFORE
    with TestClient(app, headers={"x-fxlens-key": "key-1"}) as c:
        yield c
    sys.modules.pop("fxlens.api.hosted", None)


def test_the_address_needs_the_key_and_is_silent_unless_told_to_send(client):
    refused = client.post("/api/jobs/alerts", json={"send": True}, headers={"x-fxlens-key": "no"})
    assert refused.status_code == 401
    with responses.RequestsMock():  # any call to Telegram would fail here
        answer = client.post("/api/jobs/alerts", json={})
    assert answer.status_code == 200
    assert (answer.json()["mode"], answer.json()["alerts"]) == ("silent", 1)


def test_the_address_sends_to_telegram(client):
    with responses.RequestsMock() as rsps:
        rsps.post("https://api.telegram.org/bot1:T/sendMessage", json={"ok": True, "result": {}})
        answer = client.post("/api/jobs/alerts", json={"send": True})
    assert (answer.status_code, answer.json()["mode"]) == (200, "live")


def test_the_address_reports_failures(client):
    with responses.RequestsMock() as rsps:
        rsps.post(
            "https://api.telegram.org/bot1:T/sendMessage",
            status=401,
            json={"ok": False, "description": "Unauthorized"},
        )
        answer = client.post("/api/jobs/alerts", json={"send": True})
    assert answer.status_code == 500
    assert answer.json()["errors"] == ["alerts: sendMessage: Unauthorized"]


@pytest.mark.parametrize("name", ["OANDA_API_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"])
def test_a_missing_setting_is_named(client, monkeypatch, name):
    monkeypatch.setenv(name, "")
    answer = client.post("/api/jobs/alerts", json={"send": True})
    assert answer.status_code == 503 and answer.json()["detail"] == f"{name} is not set"


def test_the_local_api_has_no_such_address(db):
    with TestClient(create_app(db)) as c:
        assert c.post("/api/jobs/alerts", json={}).status_code == 404


def test_status_fails_when_the_timer_stops(db, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db.url.render_as_string(hide_password=False))
    run = CliRunner()
    assert run.invoke(cli, ["alerts", "status"]).exit_code == 1  # never ran
    record_run(db, COMMAND, "live", datetime.now(UTC) - timedelta(minutes=10))
    assert run.invoke(cli, ["alerts", "status"]).exit_code == 0
    assert run.invoke(cli, ["alerts", "status", "--max-age", "5"]).exit_code == 1
