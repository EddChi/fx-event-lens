"""Releases since 2017 beside the recent ones (spec section 34): the usual figures keep to the
recent ones, the long view shows them all, and settled releases are left alone."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from fxlens.alerts import past_moves
from fxlens.api.app import create_app, get_now
from fxlens.backtest import run_backtest
from fxlens.compute_reactions import compute_reactions, settled_releases
from fxlens.db.models import Candle, EventOccurrence, ReactionMetric
from fxlens.domain.backtest import Rule
from fxlens.seed import run_seed
from fxlens.summaries import past_t60

NOW = datetime(2026, 12, 27, tzinfo=UTC)
OLD = datetime(2020, 3, 11, 12, 30, tzinfo=UTC)
RECENT = datetime(2026, 11, 10, 13, 30, tzinfo=UTC)
YESTERDAY = NOW - timedelta(days=1)


def add_release(engine, at: datetime, drop: str) -> None:
    """A CPI release above its forecast, after which the pair falls at once by `drop`."""
    with engine.begin() as conn:
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_CPI", release_at_utc=at, actual=D("0.4"), forecast=D("0.3"),
                unit="% m/m", source="fred", fetched_at=NOW,
            )
        )  # fmt: skip
        rows = []
        for m in range(-31, 121):
            c = D("1.3") - (D(drop) if m >= 0 else 0)
            rows.append(
                {"instrument": "GBP_USD", "granularity": "M1", "ts_utc": at + timedelta(minutes=m),
                 "o": c, "h": c, "l": c, "c": c, "bid_c": c - D("0.0001"), "ask_c": c + D("0.0001"),
                 "volume": 1, "complete": True, "source": "test"}
            )  # fmt: skip
        conn.execute(insert(Candle), rows)


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    add_release(engine, OLD, "0.0100")
    add_release(engine, RECENT, "0.0010")
    compute_reactions(engine, "US_CPI", "GBP_USD", NOW)
    return engine


@pytest.fixture
def client(db):
    app = create_app(db)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as c:
        yield c


def test_usual_figures_keep_to_recent_releases(db, client):
    with db.connect() as conn:
        moves = past_moves(conn, "US_CPI")
        assert (moves.releases, moves.median_t60) == (1, 10.0)
        assert past_t60(conn, "US_CPI", NOW) == [D("-10.0")]
    trades = run_backtest(db, Rule(1, 60), "GBP_USD", ["US_CPI"], NOW).trades
    assert [t.trade.release_at for t in trades] == [RECENT]
    cpi = next(e for e in client.get("/api/events").json() if e["code"] == "US_CPI")
    assert (cpi["releases"], cpi["reactions"], cpi["median_size_t60"]) == (1, 1, 10.0)


def test_history_says_how_far_back_it_goes(client):
    body = client.get("/api/events/US_CPI/history?limit=1").json()
    assert (len(body["releases"]), body["total"]) == (1, 2)
    assert body["oldest_at_utc"] == "2020-03-11T12:30:00Z"
    body = client.get("/api/events/US_CPI/history?limit=200").json()
    assert [r["metrics"]["pips_t60"] for r in body["releases"]] == [-10.0, -100.0]
    body = client.get("/api/events/US_PPI/history").json()
    assert (body["total"], body["oldest_at_utc"]) == (0, None)


def test_paths_can_include_an_older_release(client):
    url = "/api/events/US_CPI/paths?limit=1"
    ids = [r["occurrence_id"] for r in client.get("/api/events/US_CPI/history").json()["releases"]]

    def shown(query: str) -> list[int]:
        return [r["occurrence_id"] for r in client.get(url + query).json()["releases"]]

    assert shown("") == ids[:1]
    assert shown(f"&include={ids[1]}") == ids
    assert shown(f"&include={ids[0]}") == ids[:1]  # already among the latest
    assert shown("&include=999999") == ids[:1]


def test_surprises_cover_every_stored_release(client):
    body = client.get("/api/events/US_CPI/surprises").json()
    assert (body["releases"], body["no_surprise"]) == (2, 0)
    every = body["groups"][0]
    assert (every["name"], every["releases"]) == ("Every surprise", 2)
    assert (every["right_t1"], every["moved_t1"]) == (2, 2)
    assert [t["exit"] for t in every["trades"]] == [15, 60]
    assert client.get("/api/events/US_ISM_MFG/surprises").json()["groups"] == []
    assert client.get("/api/events/NOPE/surprises").status_code == 404


def test_settled_releases_are_left_alone(db):
    add_release(db, YESTERDAY, "0.0020")
    compute_reactions(db, "US_CPI", "GBP_USD", NOW)
    skip = settled_releases(db, "GBP_USD", NOW)
    assert skip == {"US_CPI": {OLD, RECENT}}  # yesterday's can still change
    assert settled_releases(db, "EUR_USD", NOW) == {}
    later = NOW + timedelta(hours=1)
    assert len(compute_reactions(db, "US_CPI", "GBP_USD", later, skip["US_CPI"])) == 1
    with db.connect() as conn:
        done = select(ReactionMetric.occurrence_id).where(ReactionMetric.computed_at == later)
        assert len(conn.scalars(done).all()) == 1
