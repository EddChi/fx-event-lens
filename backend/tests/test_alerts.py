"""Telegram alerts: which releases are due, the message text, send-once, and the client."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
import requests
import responses
from sqlalchemy import func, insert, select
from typer.testing import CliRunner

from fxlens.alerts import check, compose, due_releases, past_moves, refresh_calendar_if_stale
from fxlens.db.models import AlertSent, CalendarSnapshot, EventOccurrence, ReactionMetric
from fxlens.ingest_calendar import archive
from fxlens.seed import run_seed
from fxlens.sources.forexfactory import FeedBlocked
from fxlens.sources.telegram import TelegramClient, TelegramError

NOW = datetime(2026, 12, 16, 13, 16, tzinfo=UTC)  # 14 minutes before the 13:30 releases
TOKEN = "123456:SECRET-TOKEN"
API = f"https://api.telegram.org/bot{TOKEN}"
FEED = [
    {"title": "Retail Sales m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00",
     "impact": "High", "forecast": "0.0%", "previous": "0.2%"},
    {"title": "Core Retail Sales m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00",
     "impact": "High", "forecast": "-0.1%", "previous": "0.6%"},
    {"title": "Business Inventories m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00",
     "impact": "Low", "forecast": "", "previous": ""},
    {"title": "Flash Manufacturing PMI", "country": "USD", "date": "2026-12-16T08:45:00-05:00",
     "impact": "High", "forecast": "52.0", "previous": "52.2"},
]  # fmt: skip


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(
            insert(CalendarSnapshot).values(fetched_at=NOW - timedelta(hours=1), raw_json=FEED)
        )
        for i, (t1, t60, rng) in enumerate([(2, 10, 20), (-6, -1, 30), (4, None, 25)]):
            occ = conn.execute(
                insert(EventOccurrence)
                .values(
                    event_code="US_RETAIL",
                    release_at_utc=datetime(2026, 9 + i, 15, 12, 30, tzinfo=UTC),
                    source="fred",
                    fetched_at=NOW,
                )
                .returning(EventOccurrence.id)
            ).scalar_one()
            conn.execute(
                insert(ReactionMetric).values(
                    occurrence_id=occ,
                    instrument="GBP_USD",
                    pips_t1=D(t1),
                    pips_t60=None if t60 is None else D(t60),
                    range_60=D(rng),
                    computed_at=NOW,
                )
            )
    return engine


def test_due_groups_by_release_time_and_skips_low_and_later(db):
    with db.connect() as conn:
        groups = due_releases(conn, NOW)
    assert list(groups) == [datetime(2026, 12, 16, 13, 30, tzinfo=UTC)]
    titles = [e.title for e in groups[datetime(2026, 12, 16, 13, 30, tzinfo=UTC)]]
    assert titles == ["Core Retail Sales m/m", "Retail Sales m/m"]  # PMI at 13:45 is not due yet


def test_past_moves_are_medians_of_size(db):
    with db.connect() as conn:
        moves = past_moves(conn, "US_RETAIL")
        assert past_moves(conn, "US_CPI") is None
    assert (moves.releases, moves.median_t1, moves.median_t60, moves.median_range) == (
        3, 4.0, 5.5, 25.0,
    )  # fmt: skip


def test_message_text(db):
    with db.connect() as conn:
        t, events = next(iter(due_releases(conn, NOW).items()))
        text = compose(conn, t, events, NOW)
    assert text == (
        "In 14 min: 13:30 UK time, Wed 16 Dec\n"
        "\n"
        "USD Core Retail Sales m/m: forecast -0.1%, previous 0.6%\n"
        "USD Retail Sales m/m: forecast 0.0%, previous 0.2%\n"
        "\n"
        "Retail Sales, last 3 releases, GBP/USD median move:\n"
        "after 1 min 4.0 pips, after 60 min 5.5 pips, 60 min range 25.0 pips"
    )


def test_check_sends_each_release_once(db):
    sent = []
    assert len(check(db, sent.append, NOW)) == 1
    assert check(db, sent.append, NOW + timedelta(minutes=1)) == []
    assert len(sent) == 1
    # The 13:45 PMI comes into the window later and gets its own message.
    later = check(db, sent.append, NOW + timedelta(minutes=15))
    assert len(later) == 1 and "Flash Manufacturing PMI" in later[0]
    with db.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(AlertSent)) == 2


def test_check_records_nothing_when_sending_fails(db):
    def broken(_text):
        raise TelegramError("sendMessage: Bad Request: chat not found")

    with pytest.raises(TelegramError):
        check(db, broken, NOW)
    sent = []
    check(db, sent.append, NOW + timedelta(minutes=1))  # the next pass tries again
    assert len(sent) == 1


def test_dry_run_sends_and_records_nothing(db):
    assert len(check(db, None, NOW)) == 1
    with db.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(AlertSent)) == 0


def test_no_alert_after_the_release(db):
    messages = check(db, [].append, NOW + timedelta(minutes=14, seconds=1))  # 13:30:01
    assert not any("Retail" in m for m in messages)  # only the 13:45 PMI is still ahead


def test_calendar_refresh_only_when_stale(db, tmp_path):
    calls = []

    def fetch():
        calls.append(1)
        return json.dumps(FEED)

    assert refresh_calendar_if_stale(db, fetch, tmp_path, NOW) is None  # snapshot is 1 hour old
    later = NOW + timedelta(hours=7)
    assert refresh_calendar_if_stale(db, fetch, tmp_path, later).startswith("calendar refreshed")
    assert len(calls) == 1


def test_calendar_refresh_waits_after_a_recent_attempt(db, tmp_path):
    later = NOW + timedelta(hours=7)
    archive(tmp_path, later - timedelta(minutes=10), "<html>Request Denied</html>")

    def fetch():
        raise AssertionError("should not fetch")

    assert refresh_calendar_if_stale(db, fetch, tmp_path, later) is None


def test_calendar_refresh_failure_is_a_note(db, tmp_path):
    def fetch():
        raise FeedBlocked("Request Denied")

    note = refresh_calendar_if_stale(db, fetch, tmp_path, NOW + timedelta(hours=7))
    assert note.startswith("calendar refresh skipped")


@responses.activate
def test_telegram_send():
    responses.post(f"{API}/sendMessage", json={"ok": True, "result": {"message_id": 1}})
    TelegramClient(TOKEN, "42").send("hello")
    body = json.loads(responses.calls[0].request.body)
    assert body == {"chat_id": "42", "text": "hello", "disable_web_page_preview": True}


@responses.activate
def test_telegram_errors_never_show_the_token():
    responses.post(
        f"{API}/sendMessage",
        status=400,
        json={"ok": False, "error_code": 400, "description": "Bad Request: chat not found"},
    )
    with pytest.raises(TelegramError) as err:
        TelegramClient(TOKEN, "42").send("hello")
    assert str(err.value) == "sendMessage: Bad Request: chat not found"

    responses.post(f"{API}/getUpdates", body=requests.ConnectionError(f"failed for {API}"))
    with pytest.raises(TelegramError) as err:
        TelegramClient(TOKEN).chats()
    assert TOKEN not in str(err.value)


def test_telegram_send_needs_a_chat_id():
    with pytest.raises(TelegramError, match="TELEGRAM_CHAT_ID"):
        TelegramClient(TOKEN).send("hello")


@responses.activate
def test_telegram_chats():
    responses.post(
        f"{API}/getUpdates",
        json={
            "ok": True,
            "result": [
                {"update_id": 1, "message": {"chat": {"id": 42, "first_name": "Ed"}, "text": "hi"}},
                {"update_id": 2, "message": {"chat": {"id": 42, "first_name": "Ed"}, "text": "x"}},
            ],
        },
    )
    assert TelegramClient(TOKEN).chats() == [(42, "Ed")]


def test_cli_dry_run(monkeypatch, tmp_path, seeds_dir):
    from sqlalchemy import create_engine

    from fxlens.cli import app
    from fxlens.db.models import Base

    url = f"sqlite:///{tmp_path / 't.db'}"
    eng = create_engine(url)
    Base.metadata.create_all(eng)
    run_seed(eng, seeds_dir)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr("fxlens.cli.raw_data_dir", lambda: tmp_path / "raw")
    monkeypatch.setattr("fxlens.cli.fetch_this_week", lambda: json.dumps([]))
    monkeypatch.delenv("OANDA_API_TOKEN", raising=False)
    monkeypatch.setattr("fxlens.config._load_env", lambda: None)  # ignore a real .env

    class FixedNow(datetime):  # a Sunday with nothing due, not the real clock
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    monkeypatch.setattr("fxlens.cli.datetime", FixedNow)
    result = CliRunner().invoke(app, ["alerts", "check", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Nothing due in the next 15 minutes." in result.output
    assert "No OANDA_API_TOKEN, so no post-release summaries." in result.output
    monkeypatch.setenv("OANDA_API_TOKEN", "test-token")  # nothing is due, so no request
    result = CliRunner().invoke(app, ["alerts", "check", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "No post-release summaries due" in result.output
