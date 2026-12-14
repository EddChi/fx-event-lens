"""Finnhub news ingest with mocked responses (no network)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests
import responses
from responses import matchers
from sqlalchemy import select

from fxlens.db.models import NewsItem
from fxlens.ingest_news import ingest_news
from fxlens.sources.finnhub import BASE_URL, FinnhubClient, FinnhubError, parse_news

PAYLOAD = json.loads((Path(__file__).parent / "fixtures" / "finnhub_news_forex.json").read_text())
NOW = datetime(2026, 12, 14, 13, 0, tzinfo=UTC)
NEWS_URL = f"{BASE_URL}/news"


def client() -> FinnhubClient:
    return FinnhubClient("test-key", session=requests.Session())


def test_parse_news_skips_items_without_headline():
    rows = parse_news(PAYLOAD)
    assert [r.id for r in rows] == ["7412001", "7412000"]
    assert rows[0].published_at_utc == datetime.fromtimestamp(1765716000, tz=UTC)
    assert rows[1].summary is None


@responses.activate
def test_key_is_sent_as_header_not_in_url():
    responses.get(
        NEWS_URL,
        json=PAYLOAD,
        match=[
            matchers.header_matcher({"X-Finnhub-Token": "test-key"}),
            matchers.query_param_matcher({"category": "forex", "minId": "0"}),
        ],
    )
    client().news("forex")
    assert "test-key" not in responses.calls[0].request.url


@responses.activate
@pytest.mark.parametrize("status", [401, 403])
def test_refusal_is_explained(status):
    responses.get(NEWS_URL, status=status, json={"error": "no access"})
    with pytest.raises(FinnhubError, match=f"HTTP {status}"):
        client().news("forex")


@responses.activate
def test_ingest_twice_adds_rows_once(engine, tmp_path):
    responses.get(NEWS_URL, json=PAYLOAD)
    first = ingest_news(engine, client(), "forex", tmp_path, now=NOW)
    second = ingest_news(engine, client(), "forex", tmp_path, now=NOW + timedelta(minutes=10))
    assert (first.received, first.new_rows, first.total_rows) == (3, 2, 2)
    assert (second.new_rows, second.total_rows) == (0, 2)
    with engine.connect() as conn:
        fetched = conn.scalars(select(NewsItem.fetched_at)).all()
    assert all(f.replace(tzinfo=UTC) == NOW for f in fetched)  # first fetch time kept
    archived = sorted((tmp_path / "finnhub" / "news" / "forex").iterdir())
    assert [p.name for p in archived] == ["20261214T130000Z.json", "20261214T131000Z.json"]


def test_summary_html_is_cleaned():
    rows = parse_news(
        [
            {
                "id": 1,
                "datetime": 1797232566,
                "headline": "Events &amp; data",
                "summary": "<p>EUROPEAN SESSION</p><p>Swiss data &amp; more.</p>\n  Written by X.",
            }
        ]
    )
    assert rows[0].headline == "Events & data"
    assert rows[0].summary == "EUROPEAN SESSION Swiss data & more. Written by X."
    assert rows[0].published_at_utc == datetime(2026, 12, 14, 7, 16, 6, tzinfo=UTC)
