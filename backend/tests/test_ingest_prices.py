import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import responses
from sqlalchemy import select

from fxlens.db.models import Candle
from fxlens.ingest_prices import archive_path, dedupe, event_windows, ingest_range
from fxlens.seed import run_seed
from fxlens.sources.oanda import CandleRequest, OandaClient

FIXTURE = Path(__file__).parent / "fixtures" / "oanda_candles_gbpusd_m1.json"
BASE = "https://api-fxpractice.oanda.com"
URL = f"{BASE}/v3/instruments/GBP_USD/candles"
REQ = CandleRequest(
    "GBP_USD",
    "M1",
    datetime(2026, 12, 10, 13, 28, tzinfo=UTC),
    datetime(2026, 12, 10, 13, 31, tzinfo=UTC),
)


def _payload():
    return json.loads(FIXTURE.read_text())


@responses.activate
def test_ingest_is_idempotent_and_completes_candles(engine, tmp_path):
    first = _payload()
    second = copy.deepcopy(first)
    second["candles"][2]["complete"] = True
    second["candles"][2]["volume"] = 88
    responses.get(URL, json=first)
    responses.get(URL, json=second)
    client = OandaClient(BASE, "test-token")

    r1 = ingest_range(engine, client, REQ, tmp_path)
    r2 = ingest_range(engine, client, REQ, tmp_path)

    assert r1.rows_in_range == r2.rows_in_range == 3
    with engine.connect() as conn:
        last = conn.execute(
            select(Candle.complete, Candle.volume).order_by(Candle.ts_utc.desc()).limit(1)
        ).one()
    assert tuple(last) == (True, 88)

    sent = responses.calls[0].request
    assert sent.headers["Authorization"] == "Bearer test-token"
    assert "price=MBA" in sent.url
    assert "from=2026-12-10T13%3A28%3A00Z" in sent.url
    assert archive_path(tmp_path, REQ).exists()


def test_dedupe_keeps_one_row_per_candle():
    row = {"instrument": "GBP_USD", "granularity": "M1", "ts_utc": 1, "c": 1}
    assert dedupe([row, {**row, "c": 2}]) == [{**row, "c": 2}]


def test_event_windows_cover_past_releases_only(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    now = datetime(2026, 12, 14, tzinfo=UTC)
    windows = event_windows(
        engine, "US_FOMC", "GBP_USD", "M1", timedelta(minutes=30), timedelta(minutes=120), now
    )
    assert len(windows) == 79  # every meeting from 2017 to 2026; 2027 is in the future
    last = windows[-1]
    release = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)  # 14:00 New York
    assert last.start == release - timedelta(minutes=31)
    assert last.end == release + timedelta(minutes=121)
