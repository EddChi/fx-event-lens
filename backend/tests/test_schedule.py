"""Future release dates from FRED and the ONS, and the endpoint that lists them (spec
section 29)."""

from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import pytest
import responses
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select

from fxlens.alerts import due_releases
from fxlens.api.app import create_app, get_now
from fxlens.db.models import (
    CalendarSnapshot,
    EventDefinition,
    EventOccurrence,
    ScheduledRelease,
)
from fxlens.ingest_schedule import US_DATES_FILE, ingest_schedule, read_us_dates
from fxlens.seed import run_seed
from fxlens.sources.fred import BASE_URL as FRED_URL
from fxlens.sources.fred import FredClient
from fxlens.sources.ons import BASE_URL as ONS_URL
from fxlens.sources.ons import OnsClient

NOW = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)
CPI, NFP, GDP = 10, 50, 53


class FakeFred:
    def __init__(self, dates):
        self.dates = dates

    def scheduled_dates(self, release_id, start):
        return {"release_dates": [{"date": d} for d in self.dates.get(release_id, [])]}


class FakeOns:
    """The shape of the live answer on 24 Dec 2026: the bulletin, its time series and
    other releases that match the search words."""

    def __init__(self, cancelled=False):
        self.cancelled = cancelled

    def releases(self, query, since, until, upcoming=False):
        assert upcoming
        if query != "consumer price inflation":
            return {"releases": []}
        titles = [
            "Producer price inflation, UK: December 2026 including services",
            "Consumer price inflation, UK: December 2026",
            "Consumer price inflation, UK: December 2026 time series",
        ]
        return {
            "releases": [
                {"description": {"title": t, "release_date": "2027-01-20T07:00:00.000Z",
                                 "published": False, "cancelled": self.cancelled}}
                for t in titles
            ]
        }  # fmt: skip


@pytest.fixture
def no_us_dates(tmp_path):
    """A seeds folder whose US date file is empty."""
    (tmp_path / US_DATES_FILE).write_text("event_code,date\n")
    return tmp_path


@pytest.fixture
def db(engine, seeds_dir, no_us_dates):
    run_seed(engine, seeds_dir)
    fred = FakeFred(
        {CPI: ["2026-12-10", "2027-01-13", "2027-08-11"], NFP: ["2027-01-08"], GDP: ["2027-01-28"]}
    )
    counts = ingest_schedule(engine, fred, FakeOns(), NOW, no_us_dates)
    # The past date and the one beyond the horizon are left out.
    assert (counts["US_CPI"], counts["US_NFP"], counts["US_PCE"], counts["UK_CPI"]) == (1, 1, 0, 1)
    return engine


@pytest.fixture
def client(db):
    app = create_app(db)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as c:
        yield c


def listed(client, query=""):
    rows = client.get(f"/api/events/upcoming{query}").json()
    return [(r["release_at_utc"], r["event_code"], r["title"], r["source"]) for r in rows]


def test_lists_official_dates_and_central_banks_in_order(client):
    assert listed(client, "?days=35") == [
        ("2026-12-30T19:00:00Z", "US_FOMC_MIN", "FOMC meeting minutes", "seed"),
        ("2027-01-05T15:00:00Z", "US_ISM_MFG", "ISM Manufacturing PMI", "seed"),
        ("2027-01-07T15:00:00Z", "US_ISM_SVC", "ISM Services PMI", "seed"),
        ("2027-01-08T13:30:00Z", "US_NFP", "Non-Farm Payrolls", "fred"),
        ("2027-01-13T13:30:00Z", "US_CPI", "CPI (headline and core)", "fred"),
        ("2027-01-20T07:00:00Z", "UK_CPI", "UK CPI", "ons"),
        ("2027-01-27T19:00:00Z", "US_FOMC", "FOMC rate decision", "seed"),
        ("2027-01-28T13:30:00Z", "US_GDP", "GDP", "fred"),  # may be any of the three estimates
    ]


def test_filters_by_currency_and_impact(client):
    assert [c for _, c, _, _ in listed(client, "?days=35&ccy=GBP")] == ["UK_CPI"]
    assert [c for _, c, _, _ in listed(client, "?days=35&impact=medium")] == [
        "US_UMICH",
        "US_CB_CONF",
    ]


def test_a_release_in_the_weekly_calendar_is_listed_once_and_its_way(client, db):
    # The calendar has the CPI of 13 January a day earlier, and payrolls as medium impact.
    feed = [
        {"title": "CPI m/m", "country": "USD", "date": "2027-01-12T08:30:00-05:00",
         "impact": "High", "forecast": "0.3%", "previous": "0.2%"},
        {"title": "Non-Farm Employment Change", "country": "USD",
         "date": "2027-01-08T08:30:00-05:00", "impact": "Medium", "forecast": "", "previous": ""},
    ]  # fmt: skip
    with db.begin() as conn:
        conn.execute(insert(CalendarSnapshot).values(fetched_at=NOW, raw_json=feed))
    high = listed(client, "?days=35&ccy=USD")
    assert [r for r in high if r[1] == "US_CPI"] == [
        ("2027-01-12T13:30:00Z", "US_CPI", "CPI m/m", "forexfactory")
    ]
    assert "US_NFP" not in [r[1] for r in high]
    both = listed(client, "?days=35&ccy=USD&impact=high,medium")
    assert [r[3] for r in both if r[1] == "US_NFP"] == ["forexfactory"]
    assert "US_GDP" in [r[1] for r in high]  # not in the calendar, so the official date stays


def stored(engine, code):
    query = select(ScheduledRelease.release_at_utc, ScheduledRelease.source)
    with engine.connect() as conn:
        rows = conn.execute(query.where(ScheduledRelease.event_code == code))
        return sorted((t.date().isoformat(), source) for t, source in rows)


def test_seed_file_fills_in_after_the_last_date_fred_has(db, seeds_dir):
    seed = f"seed:{US_DATES_FILE}"
    # FRED had no 2027 dates at all on 24 Dec 2026.
    ingest_schedule(db, FakeFred({}), None, NOW, seeds_dir)
    assert stored(db, "US_CPI") == [("2027-01-13", seed), ("2027-02-11", seed)]
    # Where FRED has a date it wins, here one moved a day later.
    ingest_schedule(db, FakeFred({CPI: ["2027-01-14"]}), None, NOW, seeds_dir)
    assert stored(db, "US_CPI") == [("2027-01-14", "fred"), ("2027-02-11", seed)]


def test_seed_file_covers_every_us_data_event_through_the_year(db, seeds_dir):
    dates = read_us_dates(seeds_dir)
    with db.connect() as conn:
        with_fred = select(EventDefinition.code).where(EventDefinition.fred_release_id.is_not(None))
        assert set(dates) == set(conn.scalars(with_fred))
    for code, days in dates.items():
        assert days == sorted(days)
        if code == "US_CLAIMS":  # weekly, on Thursdays or the day before a Thursday holiday
            assert [d for d in days if d.weekday() != 3] == [date(2027, 11, 10), date(2027, 11, 24)]
            assert all(6 <= (b - a).days <= 8 for a, b in pairwise(days))
            continue
        assert len(days) == 12
        # JOLTS and ADP come out around the turn of the month, so a month can have two.
        if code not in {"US_JOLTS", "US_ADP"}:
            assert [d.month for d in days] == list(range(1, 13))
        # The schedule step fails if an event has no date in the next 60 days.
        assert all(b - a < timedelta(days=45) for a, b in pairwise(days))
        assert all(d.weekday() < 5 for d in days)


def test_a_moved_or_cancelled_release_does_not_linger(db, no_us_dates):
    fred = FakeFred({CPI: ["2027-01-14"]})
    ingest_schedule(db, fred, FakeOns(cancelled=True), NOW, no_us_dates)
    with db.connect() as conn:
        rows = conn.execute(select(ScheduledRelease.event_code, ScheduledRelease.release_at_utc))
        assert [(c, t.date()) for c, t in rows] == [("US_CPI", date(2027, 1, 14))]


def test_scheduled_dates_do_not_reach_alerts_or_history(db):
    with db.connect() as conn:
        assert due_releases(conn, datetime(2027, 1, 13, 13, 20, tzinfo=UTC)) == {}
        stored = select(func.count()).where(EventOccurrence.event_code == "US_CPI")
        assert conn.scalar(stored) == 0


@responses.activate
def test_requests_ask_for_future_releases():
    responses.get(f"{FRED_URL}/release/dates", json={"release_dates": []})
    responses.get(f"{ONS_URL}/search/releases", json={"releases": []})
    FredClient("key", min_interval=0).scheduled_dates(CPI, date(2026, 12, 24))
    OnsClient().releases("x", date(2027, 1, 4), date(2027, 2, 1), upcoming=True)
    fred, ons = (c.request.params for c in responses.calls)
    assert fred["include_release_dates_with_no_data"] == "true"
    assert (fred["realtime_start"], fred["realtime_end"]) == ("2026-12-24", "9999-12-31")
    assert ons["release-type"] == "type-upcoming"
