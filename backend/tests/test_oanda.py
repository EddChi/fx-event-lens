"""OANDA client: parsing and paging. No live API calls.

The fixture follows the documented v20 response shape (price=MBA). Values are modelled on
the 10 Dec 2026 CPI release from M1.
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import responses

from fxlens.sources.oanda import (
    MAX_CANDLES_PER_REQUEST,
    CandleRequest,
    OandaClient,
    format_oanda_time,
    parse_candles,
    parse_oanda_time,
    split_range,
)

FIXTURE = Path(__file__).parent / "fixtures" / "oanda_candles_gbpusd_m1.json"


def test_parse_oanda_time_handles_nanoseconds():
    assert parse_oanda_time("2026-12-10T13:29:00.000000000Z") == datetime(
        2026, 12, 10, 13, 29, tzinfo=UTC
    )
    assert parse_oanda_time("2026-12-10T13:29:05.123456789Z").microsecond == 123456


def test_parse_oanda_time_rejects_non_utc():
    with pytest.raises(ValueError):
        parse_oanda_time("2026-12-10T13:29:00")


def test_format_oanda_time_requires_aware_datetime():
    assert format_oanda_time(datetime(2026, 12, 10, 13, 0, tzinfo=UTC)) == "2026-12-10T13:00:00Z"
    with pytest.raises(ValueError):
        format_oanda_time(datetime(2026, 12, 10, 13, 0))


def test_parse_candles_keeps_exact_prices():
    rows = parse_candles(json.loads(FIXTURE.read_text()), "GBP_USD", "M1")
    assert len(rows) == 3
    baseline = rows[1]
    assert baseline["ts_utc"] == datetime(2026, 12, 10, 13, 29, tzinfo=UTC)
    assert baseline["c"] == Decimal("1.30239")
    assert baseline["bid_c"] == Decimal("1.30216")
    assert baseline["ask_c"] == Decimal("1.30262")
    assert baseline["volume"] == 57
    assert rows[2]["complete"] is False


def test_split_range_covers_range_without_gaps_or_overlap():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    end = start + timedelta(days=10)
    chunks = split_range(CandleRequest("GBP_USD", "M1", start, end))
    assert chunks[0].start == start
    assert chunks[-1].end == end
    for a, b in zip(chunks, chunks[1:], strict=False):
        assert a.end == b.start
    for c in chunks:
        assert (c.end - c.start) <= timedelta(minutes=MAX_CANDLES_PER_REQUEST)
    assert len(chunks) == 4  # 14,400 minutes / 4,000 per request


def test_split_range_rejects_bad_input():
    t = datetime(2026, 12, 1, tzinfo=UTC)
    with pytest.raises(ValueError):
        split_range(CandleRequest("GBP_USD", "M1", t, t))
    with pytest.raises(ValueError):
        split_range(CandleRequest("GBP_USD", "H4", t, t + timedelta(hours=1)))


@responses.activate
def test_client_retries_a_gateway_timeout():
    url = "https://api-fxpractice.oanda.com/v3/instruments/GBP_USD/candles"
    payload = json.loads(FIXTURE.read_text())
    responses.get(url, status=504)
    responses.get(url, json=payload)
    client = OandaClient("https://api-fxpractice.oanda.com", "test-token")
    start = datetime(2026, 12, 10, 13, 28, tzinfo=UTC)
    got = client.fetch(CandleRequest("GBP_USD", "M1", start, start + timedelta(minutes=3)))
    assert got == payload
    assert len(responses.calls) == 2


def test_sessions_made_in_worker_threads_carry_the_token():
    from concurrent.futures import ThreadPoolExecutor

    from fxlens.sources.oanda import OandaClient

    client = OandaClient("https://api-fxpractice.oanda.com", "tok")
    with ThreadPoolExecutor(max_workers=2) as pool:
        sessions = list(pool.map(lambda _: client.session, range(2)))
    assert client.session is client.session  # same thread, same session
    assert all(s.headers["Authorization"] == "Bearer tok" for s in sessions)
