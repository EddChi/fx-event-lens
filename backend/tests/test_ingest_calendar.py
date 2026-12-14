"""Forex Factory calendar snapshots with a canned feed (no network)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests
import responses
from sqlalchemy import func, select

from fxlens.db.models import CalendarSnapshot
from fxlens.ingest_calendar import TooSoon, archive_dir, ingest_calendar, last_fetch
from fxlens.sources.forexfactory import (
    THIS_WEEK_URL,
    FeedBlocked,
    fetch_this_week,
    parse_events,
    parse_feed_text,
)

FEED = (Path(__file__).parent / "fixtures" / "ff_calendar_thisweek.json").read_text()
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
BLOCK_PAGE = "<html><head><title>Request Denied</title></head><body>Denied</body></html>"


def snapshots(engine) -> int:
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(CalendarSnapshot))


def test_parse_events_converts_to_utc():
    events = parse_events(parse_feed_text(FEED))
    assert len(events) == 7
    fomc = events[2]
    assert (fomc.title, fomc.currency, fomc.impact) == ("Federal Funds Rate", "USD", "High")
    assert fomc.at_utc == datetime(2026, 12, 16, 19, 0, tzinfo=UTC)
    assert (fomc.forecast, fomc.previous) == ("3.50%", "3.50%")
    # 07:00 New York is 12:00 London in December, the usual BoE time.
    assert events[3].at_utc == datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert events[5].forecast == ""


def test_parse_events_tolerates_bad_dates():
    events = parse_events([{"title": "x", "country": "USD", "date": "Tentative"}, {}])
    assert events[0].at_utc is None
    assert events[1].title == "" and events[1].at_utc is None


def test_block_page_is_reported():
    with pytest.raises(FeedBlocked, match="did not return JSON"):
        parse_feed_text(BLOCK_PAGE)
    with pytest.raises(FeedBlocked, match="expected a list"):
        parse_feed_text('{"error": "x"}')


@responses.activate
def test_fetch_this_week_reports_http_block():
    responses.get(THIS_WEEK_URL, status=429, body="slow down")
    with pytest.raises(FeedBlocked, match="429"):
        fetch_this_week(requests.Session())


@responses.activate
def test_fetch_this_week_returns_body():
    responses.get(THIS_WEEK_URL, body=FEED, content_type="application/json")
    assert fetch_this_week(requests.Session()) == FEED


def test_same_feed_twice_stores_one_snapshot(engine, tmp_path):
    first = ingest_calendar(engine, lambda: FEED, tmp_path, now=NOW)
    second = ingest_calendar(engine, lambda: FEED, tmp_path, now=NOW + timedelta(hours=1))
    assert first.stored and not second.stored
    assert snapshots(engine) == 1
    assert len(list(archive_dir(tmp_path).iterdir())) == 2  # both fetches archived


def test_changed_feed_is_stored_again(engine, tmp_path):
    ingest_calendar(engine, lambda: FEED, tmp_path, now=NOW)
    changed = FEED.replace('"forecast": "0.2%"', '"forecast": "0.3%"')
    result = ingest_calendar(engine, lambda: changed, tmp_path, now=NOW + timedelta(hours=1))
    assert result.stored and result.snapshot_count == 2
    with engine.connect() as conn:
        first = conn.scalar(select(CalendarSnapshot.raw_json).order_by(CalendarSnapshot.id))
    assert first[1]["forecast"] == "0.2%"  # older snapshot left as it was


def test_refuses_to_fetch_twice_within_five_minutes(engine, tmp_path):
    ingest_calendar(engine, lambda: FEED, tmp_path, now=NOW)
    calls = []

    def fetch():
        calls.append(1)
        return FEED

    with pytest.raises(TooSoon, match="Wait 180s"):
        ingest_calendar(engine, fetch, tmp_path, now=NOW + timedelta(minutes=2))
    assert calls == []
    ingest_calendar(engine, fetch, tmp_path, now=NOW + timedelta(minutes=2), force=True)
    assert calls == [1]


def test_block_page_is_archived_and_counts_as_a_fetch(engine, tmp_path):
    with pytest.raises(FeedBlocked):
        ingest_calendar(engine, lambda: BLOCK_PAGE, tmp_path, now=NOW)
    assert snapshots(engine) == 0
    assert last_fetch(tmp_path) == NOW
    assert (archive_dir(tmp_path) / "20261214T090000Z.txt").read_text() == BLOCK_PAGE
