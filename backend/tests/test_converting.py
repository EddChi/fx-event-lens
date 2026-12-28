"""GET /api/converting and the releases that share a minute. No network."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert

from fxlens.api.app import create_app, get_now
from fxlens.converting import calendar_end
from fxlens.db.models import CalendarSnapshot, EventOccurrence, ScheduledRelease
from fxlens.seed import run_seed
from fxlens.sources.forexfactory import parse_events

THURSDAY = datetime(2026, 12, 17, 13, 45, tzinfo=UTC)
FEED = [
    {"title": title, "country": ccy, "date": at, "impact": impact, "forecast": "", "previous": ""}
    for title, ccy, at, impact in [
        ("Official Bank Rate", "GBP", "2026-12-17T07:00:00-05:00", "High"),  # over an hour ago
        ("Unemployment Claims", "USD", "2026-12-17T08:30:00-05:00", "Medium"),
        ("Prelim GDP q/q", "USD", "2026-12-18T08:30:00-05:00", "High"),
        ("Natural Gas Storage", "USD", "2026-12-17T10:30:00-05:00", "Low"),
        ("German ifo Business Climate", "EUR", "2026-12-18T04:00:00-05:00", "Medium"),
    ]
]


@pytest.fixture
def ask(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(insert(CalendarSnapshot).values(fetched_at=THURSDAY, raw_json=FEED))
        at = datetime(2026, 12, 18, 13, 30, tzinfo=UTC)
        for code, t in [("US_GDP", at), ("US_PPI", at + timedelta(days=3))]:
            conn.execute(
                insert(ScheduledRelease).values(
                    event_code=code, release_at_utc=t, source="fred", fetched_at=THURSDAY
                )
            )

    def get(now: datetime, pair: str = "GBP_USD") -> dict:
        app = create_app(engine)
        app.dependency_overrides[get_now] = lambda: now
        with TestClient(app) as client:
            return client.get("/api/converting", params={"pair": pair}).json()

    return get


def test_calendar_ends_at_saturday_midnight_in_new_york():
    end = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)
    assert calendar_end(parse_events(FEED)) == end
    sunday = [FEED[0] | {"date": "2026-12-13T18:00:00-05:00"}]  # the first day of the week
    assert calendar_end(parse_events(sunday)) == end
    assert calendar_end([]) is None


def test_an_hour_back_and_a_day_ahead(ask):
    body = ask(THURSDAY)
    # The calendar's own line for GDP, not the official date's: it is the second estimate.
    assert [(e["title"], e["event_code"]) for e in body["events"]] == [
        ("Unemployment Claims", "US_CLAIMS"),
        ("Prelim GDP q/q", None),
    ]
    assert body["until"] == "2026-12-18T13:45:00Z"
    assert body["calendar_until"] == "2026-12-20T05:00:00Z"
    assert "German ifo Business Climate" in [e["title"] for e in ask(THURSDAY, "EUR_USD")["events"]]


def test_official_dates_past_the_end_of_the_calendar(ask):
    body = ask(datetime(2026, 12, 20, 20, 0, tzinfo=UTC))
    assert [e["event_code"] for e in body["events"]] == ["US_PPI"]
    assert body["calendar_until"] < "2026-12-20T20:00:00Z"


def test_history_names_the_events_out_in_the_same_minute(engine, ask):
    at = datetime(2026, 9, 29, 14, 0, tzinfo=UTC)
    with engine.begin() as conn:  # the seeds have consumer confidence on that day
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_JOLTS", release_at_utc=at, source="test", fetched_at=at
            )
        )
    app = create_app(engine)
    app.dependency_overrides[get_now] = lambda: THURSDAY
    with TestClient(app) as client:
        rows = client.get("/api/events/US_CB_CONF/history?limit=8").json()["releases"]
    shared = {r["release_at_utc"]: r["shared_with"] for r in rows}
    assert shared.pop("2026-09-29T14:00:00Z") == ["JOLTS job openings"]
    assert set(map(tuple, shared.values())) == {()}
