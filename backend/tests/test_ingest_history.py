"""FRED history ingest with mocked responses. The FRED payload shapes follow
https://fred.stlouisfed.org/docs/api/fred/release_dates.html and series_observations.html.
"""

import json
import shutil
from datetime import UTC, date, datetime
from decimal import Decimal as D
from urllib.parse import parse_qs, urlparse

import pytest
import responses
from sqlalchemy import func, insert, select

from fxlens.db.models import EventOccurrence, ReactionMetric
from fxlens.ingest_history import first_print, ingest_history
from fxlens.seed import run_seed
from fxlens.sources.fred import FredClient, parse_observations

BASE = "https://api.stlouisfed.org/fred"


def obs(*pairs):
    return [(date.fromisoformat(d), D(v)) for d, v in pairs]


# ---- first_print -----------------------------------------------------------------


def test_first_print_new_month():
    today = obs(("2026-09-01", "100"), ("2026-10-01", "101"), ("2026-11-01", "101.505"))
    before = today[:-1]
    result = first_print(today, before, "pct_change")
    assert result["actual"] == D("0.50")
    assert result["previous"] == D("1.00")
    assert result["unit"] == "% m/m"


def test_first_print_skips_release_without_new_period():
    # GDP second estimate: same newest quarter as the day before, only revised.
    today = obs(("2026-01-01", "100"), ("2026-04-01", "101"), ("2026-07-01", "102.1"))
    before = obs(("2026-01-01", "100"), ("2026-04-01", "101"), ("2026-07-01", "102"))
    assert first_print(today, before, "annualised_pct_change") is None


def test_first_print_leaves_actual_empty_over_a_missing_month():
    # October 2025 CPI was never published (US government shutdown).
    today = obs(("2025-08-01", "100"), ("2025-09-01", "100.3"), ("2025-11-01", "100.9"))
    before = obs(("2025-08-01", "100"), ("2025-09-01", "100.3"))
    result = first_print(today, before, "pct_change")
    assert result["actual"] is None
    assert result["previous"] == D("0.30")


def test_first_print_of_a_weekly_figure():
    today = obs(("2026-11-28", "220000"), ("2026-12-05", "214000"), ("2026-12-12", "230000"))
    result = first_print(today, today[:-1], "claims")
    assert (result["actual"], result["previous"], result["unit"]) == (D("230"), D("214"), "claims")
    gap = [today[0], today[2]]  # a week is missing
    assert first_print(gap, today[:1], "claims")["actual"] is None


# ---- parse_observations --------------------------------------------------------------


def test_parse_observations_picks_the_vintage_for_a_day():
    # September revised on 10 Nov, October first published on 10 Nov.
    payload = {
        "observations": [
            {"realtime_start": "2026-11-09", "realtime_end": "2026-11-09",
             "date": "2026-09-01", "value": "322.0"},
            {"realtime_start": "2026-11-10", "realtime_end": "9999-12-31",
             "date": "2026-09-01", "value": "322.1"},
            {"realtime_start": "2026-11-10", "realtime_end": "9999-12-31",
             "date": "2026-10-01", "value": "322.966"},
            {"realtime_start": "2026-11-09", "realtime_end": "9999-12-31",
             "date": "2026-08-01", "value": "."},
        ]
    }  # fmt: skip
    assert parse_observations(payload, as_of=date(2026, 11, 9)) == obs(("2026-09-01", "322.0"))
    assert parse_observations(payload, as_of=date(2026, 11, 10)) == obs(
        ("2026-09-01", "322.1"), ("2026-10-01", "322.966")
    )


# ---- ingest_history ----------------------------------------------------------------

CPI_RELEASES = ["2026-10-15", "2026-11-10", "2026-12-10"]
# CPIAUCSL levels by month, and the release on which each month first appeared.
LEVELS = {
    "2026-07-01": ("2026-08-12", "320.0"),
    "2026-08-01": ("2026-09-11", "321.0"),
    "2026-09-01": ("2026-10-15", "322.0"),
    "2026-10-01": ("2026-11-10", "322.966"),
    "2026-11-01": ("2026-12-10", "323.9"),
}


def _release_dates(request):
    return (
        200,
        {},
        _json({"release_dates": [{"release_id": 10, "date": d} for d in CPI_RELEASES]}),
    )


def _observations(request):
    """Mimics ALFRED: each row carries the real-time period in which it was the published value."""
    q = parse_qs(urlparse(request.url).query)
    assert q["api_key"] == ["test-key"]
    start, end = q["realtime_start"][0], q["realtime_end"][0]
    assert start < end  # one request covers the day before and the release day
    rows = [
        {"realtime_start": max(published, start), "realtime_end": "9999-12-31",
         "date": month, "value": value}
        for month, (published, value) in LEVELS.items()
        if published <= end
    ]  # fmt: skip
    return (200, {}, _json({"observations": rows}))


def _json(data):
    return json.dumps(data)


@responses.activate
def test_ingest_history_stores_first_print_and_is_idempotent(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    responses.add_callback(responses.GET, f"{BASE}/release/dates", callback=_release_dates)
    responses.add_callback(responses.GET, f"{BASE}/series/observations", callback=_observations)
    client = FredClient("test-key", min_interval=0)

    span = (date(2026, 10, 1), date(2026, 12, 14))
    r1 = ingest_history(engine, client, "US_CPI", *span, tmp_path, seeds_dir)
    r2 = ingest_history(engine, client, "US_CPI", *span, tmp_path, seeds_dir)

    assert r1.release_dates == 3
    observation_calls = [c for c in responses.calls if "series/observations" in c.request.url]
    assert len(observation_calls) == 6  # one per release date, two runs
    assert r1.new_period_releases == 3
    assert r1.rows_for_event == r2.rows_for_event == 3
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                EventOccurrence.release_at_utc,
                EventOccurrence.actual,
                EventOccurrence.previous,
                EventOccurrence.unit,
            )
            .where(EventOccurrence.event_code == "US_CPI")
            .order_by(EventOccurrence.release_at_utc)
        ).all()
    dec = rows[-1]
    # 08:30 New York on 10 Dec 2026 is 13:30 UTC.
    assert dec.release_at_utc.replace(tzinfo=UTC) == datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
    assert D(str(dec.actual)) == D("0.2892")  # 323.9 / 322.966
    assert D(str(dec.previous)) == D("0.3000")  # 322.966 / 322.0
    assert dec.unit == "% m/m"
    # 15 Oct 2026: New York still on summer time, so 12:30 UTC.
    assert rows[0].release_at_utc.replace(tzinfo=UTC) == datetime(2026, 10, 15, 12, 30, tzinfo=UTC)
    assert (tmp_path / "fred" / "observations" / "CPIAUCSL" / "2026-12-10.json").exists()


def test_ingest_history_rejects_events_without_fred_series(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    client = FredClient("test-key", min_interval=0)
    with pytest.raises(ValueError, match="no FRED"):
        ingest_history(
            engine, client, "UK_CPI", date(2026, 1, 1), date(2026, 2, 1), tmp_path, seeds_dir
        )


@responses.activate
def test_jobless_claims_leave_out_weeks_shared_with_another_release(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    weeks = {"2026-12-03": "2026-11-28", "2026-12-10": "2026-12-05"}  # release day: week
    responses.get(f"{BASE}/release/dates", json={"release_dates": [{"date": day} for day in weeks]})
    responses.get(
        f"{BASE}/series/observations",
        json={
            "observations": [
                {"realtime_start": day, "realtime_end": "9999-12-31", "date": week, "value": "2E5"}
                for day, week in weeks.items()
            ]
        },
    )
    client = FredClient("test-key", min_interval=0)

    def claims() -> list[int]:
        span = (date(2026, 12, 1), date(2026, 12, 14))
        ingest_history(engine, client, "US_CLAIMS", *span, tmp_path, seeds_dir)
        query = select(EventOccurrence.release_at_utc).order_by(EventOccurrence.release_at_utc)
        with engine.connect() as conn:
            return [
                t.day for t in conn.scalars(query.where(EventOccurrence.event_code == "US_CLAIMS"))
            ]

    assert claims() == [3, 10]
    with engine.begin() as conn:  # CPI of the 10th arrives later, after a reaction was stored
        at = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
        row = {"release_at_utc": at, "source": "test", "fetched_at": at}
        conn.execute(insert(EventOccurrence).values(event_code="US_CPI", **row))
        shared = conn.scalar(
            select(EventOccurrence.id).where(
                EventOccurrence.event_code == "US_CLAIMS", EventOccurrence.release_at_utc == at
            )
        )
        conn.execute(
            insert(ReactionMetric).values(
                occurrence_id=shared, instrument="GBP_USD", computed_at=at
            )
        )
    assert claims() == [3]
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(ReactionMetric)) == 0


@responses.activate
def test_an_unusual_release_time_from_the_seeds(engine, seeds_dir, tmp_path):
    copy = tmp_path / "seeds"
    shutil.copytree(seeds_dir, copy)
    with (copy / "release_time_exceptions.csv").open("a", encoding="utf-8") as f:
        f.write("US_CPI,2026-12-10,10:00,test\n")
    run_seed(engine, copy)
    responses.add_callback(responses.GET, f"{BASE}/release/dates", callback=_release_dates)
    responses.add_callback(responses.GET, f"{BASE}/series/observations", callback=_observations)
    client = FredClient("test-key", min_interval=0)
    span = (date(2026, 10, 1), date(2026, 12, 14))
    ingest_history(engine, client, "US_CPI", *span, tmp_path, copy)
    with engine.connect() as conn:
        newest = conn.scalar(
            select(func.max(EventOccurrence.release_at_utc)).where(
                EventOccurrence.event_code == "US_CPI"
            )
        )
    assert newest.replace(tzinfo=UTC) == datetime(2026, 12, 10, 15, 0, tzinfo=UTC)


@responses.activate
def test_cli_ingest_history(engine, seeds_dir, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from fxlens.cli import app

    run_seed(engine, seeds_dir)
    monkeypatch.setenv("DATABASE_URL", str(engine.url.render_as_string(hide_password=False)))
    monkeypatch.setenv("FRED_API_KEY", "test-key")
    monkeypatch.chdir(seeds_dir.parent)
    monkeypatch.setattr("fxlens.sources.fred.MIN_SECONDS_BETWEEN_REQUESTS", 0)
    monkeypatch.setattr("fxlens.cli.raw_data_dir", lambda: tmp_path)
    responses.add_callback(responses.GET, f"{BASE}/release/dates", callback=_release_dates)
    responses.add_callback(responses.GET, f"{BASE}/series/observations", callback=_observations)

    result = CliRunner(env={"COLUMNS": "200"}).invoke(
        app,
        [
            "ingest",
            "history",
            "--event",
            "US_CPI",
            "--since",
            "2026-10-01",
            "--until",
            "2026-12-14",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "3 with a new period stored" in result.output
