"""Releases out in the same minute as another tracked event. No network."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import insert

from fxlens.api.app import create_app, get_now
from fxlens.db.models import EventOccurrence
from fxlens.seed import run_seed

NOW = datetime(2026, 12, 17, 13, 45, tzinfo=UTC)


def test_history_names_the_events_out_in_the_same_minute(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    at = datetime(2026, 9, 29, 14, 0, tzinfo=UTC)
    with engine.begin() as conn:  # the seeds have consumer confidence on that day
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_JOLTS", release_at_utc=at, source="test", fetched_at=at
            )
        )
    app = create_app(engine)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as client:
        rows = client.get("/api/events/US_CB_CONF/history?limit=8").json()["releases"]
    shared = {r["release_at_utc"]: r["shared_with"] for r in rows}
    assert shared.pop("2026-09-29T14:00:00Z") == ["JOLTS job openings"]
    assert set(map(tuple, shared.values())) == {()}
