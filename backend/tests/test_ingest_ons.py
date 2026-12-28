"""UK releases from the ONS with canned responses (no network). The fixtures follow the
response shapes checked against the live API on 18 Dec 2026."""

import copy
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
import responses
from sqlalchemy import select

from fxlens.db.models import EventOccurrence
from fxlens.ingest_ons import ingest_ons
from fxlens.seed import run_seed
from fxlens.sources.ons import BASE_URL, ONS_EVENTS, OnsClient, parse_months, parse_releases

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


class FakeOns:
    def __init__(self, releases: dict, series: dict):
        self._releases, self._series = releases, series
        self.calls: list[tuple] = []

    def releases(self, query, since, until):
        self.calls.append(("releases", query, since, until))
        return self._releases

    def series(self, uri):
        self.calls.append(("series", uri))
        return self._series


def cpi_client(series: dict | None = None) -> FakeOns:
    return FakeOns(load("ons_releases_cpi.json"), series or load("ons_series_d7g7.json"))


def stored(engine, code: str) -> list[tuple]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                EventOccurrence.release_at_utc,
                EventOccurrence.actual,
                EventOccurrence.previous,
                EventOccurrence.unit,
                EventOccurrence.source,
            )
            .where(EventOccurrence.event_code == code)
            .order_by(EventOccurrence.release_at_utc)
        ).all()
    out = []
    for at, actual, previous, unit, source in rows:
        at = at if at.tzinfo else at.replace(tzinfo=UTC)
        norm = [None if v is None else Decimal(v).normalize() for v in (actual, previous)]
        out.append((at, *norm, unit, source))
    return out


def test_parse_releases_keeps_only_the_bulletins():
    releases = parse_releases(load("ons_releases_cpi.json"), ONS_EVENTS["UK_CPI"])
    assert [(r.month, r.at_utc) for r in releases] == [
        (date(2026, 8, 1), datetime(2026, 9, 16, 6, 0, tzinfo=UTC)),  # 07:00 BST
        (date(2026, 10, 1), datetime(2026, 11, 18, 7, 0, tzinfo=UTC)),
        (date(2026, 11, 1), datetime(2026, 12, 16, 7, 0, tzinfo=UTC)),
    ]


def release_row(title: str, at: str, cancelled: bool = False) -> dict:
    return {"description": {"title": title, "release_date": at, "cancelled": cancelled}}


def test_title_variants():
    payload = {
        "releases": [
            release_row("Retail Sales, Great Britain: April 2025", "2025-05-23T06:00:00.000Z"),
            release_row("Retail sales, Great Britain: November 2026", "2026-12-18T07:00:00.000Z"),
            release_row("Retail sales, Great Britain: May 2025", "2025-06-20T06:00:00Z", True),
            release_row("Retail sales in Northern Ireland: 2025", "2026-01-01T09:30:00.000Z"),
            # Real 2025 and 2026 titles with a semicolon, seen on 18 Dec 2026.
            release_row("Retail Sales; Great Britain: June 2025", "2025-07-25T06:00:00.000Z"),
            release_row(
                "Retail Sales; Great Britain, December 2024 time series", "2025-01-17T07:00:00Z"
            ),
            release_row("High streets and retail areas: March 2026", "2026-03-10T09:30:00.000Z"),
        ]
    }
    releases = parse_releases(payload, ONS_EVENTS["UK_RETAIL"])
    assert [r.month for r in releases] == [
        date(2024, 12, 1), date(2025, 4, 1), date(2025, 6, 1), date(2026, 11, 1)
    ]  # fmt: skip


def test_older_titles_with_short_months():
    # Real titles of 2017.
    for code, title, month in [
        ("UK_CPI", "UK consumer price inflation: Dec 2016", date(2016, 12, 1)),
        ("UK_LABOUR", "UK labour market statistics: Sept 2017", date(2017, 6, 1)),
        ("UK_RETAIL", "Retail Sales in Great Britain: Mar 2017", date(2017, 3, 1)),
    ]:
        payload = {"releases": [release_row(title, "2017-09-13T08:30:00.000Z")]}
        assert [r.month for r in parse_releases(payload, ONS_EVENTS[code])] == [month]


def test_first_releases_at_seven_in_march_2020():
    rows = [
        # The calendar says 09:30 for both, but ONS had moved the second to 07:00.
        release_row("Consumer price inflation, UK: January 2020", "2020-02-19T09:30:00.000Z"),
        release_row("Consumer price inflation, UK: February 2020", "2020-03-25T09:30:00.000Z"),
    ]
    releases = parse_releases({"releases": rows}, ONS_EVENTS["UK_CPI"])
    assert [r.at_utc for r in releases] == [
        datetime(2020, 2, 19, 9, 30, tzinfo=UTC),
        datetime(2020, 3, 25, 7, 0, tzinfo=UTC),
    ]


def test_parse_months():
    values = parse_months(load("ons_series_d7g7.json"))
    assert values[date(2026, 11, 1)] == "3.6"
    assert parse_months({"months": [{"date": "2026 DEC", "value": ""}]}) == {}


def test_cpi_releases_with_actual_and_previous(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    client = cpi_client()

    r = ingest_ons(engine, client, "UK_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path)

    assert (r.releases, r.added, r.filled, r.total) == (3, 3, 0, 3)
    assert stored(engine, "UK_CPI") == [
        (datetime(2026, 9, 16, 6, 0, tzinfo=UTC), Decimal("3.1"), Decimal("3"), "% y/y", "ons"),
        (datetime(2026, 11, 18, 7, 0, tzinfo=UTC), Decimal("3.6"), Decimal("3.5"), "% y/y", "ons"),
        (datetime(2026, 12, 16, 7, 0, tzinfo=UTC), Decimal("3.6"), Decimal("3.6"), "% y/y", "ons"),
    ]
    assert client.calls[0] == (
        "releases",
        "consumer price inflation",
        date(2026, 9, 1),
        date(2026, 12, 18),
    )
    assert client.calls[1] == ("series", "/economy/inflationandpriceindices/timeseries/d7g7/mm23")
    assert (tmp_path / "ons" / "releases").is_dir() and (tmp_path / "ons" / "series").is_dir()

    again = ingest_ons(
        engine, cpi_client(), "UK_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path
    )
    assert (again.added, again.filled, again.total) == (0, 0, 3)


def test_first_published_figure_is_kept(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    ingest_ons(engine, cpi_client(), "UK_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path)

    revised = load("ons_series_d7g7.json")
    revised["months"][-1]["value"] = "3.7"
    ingest_ons(
        engine, cpi_client(revised), "UK_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path
    )

    assert stored(engine, "UK_CPI")[-1][1] == Decimal("3.6")


def test_missing_figure_is_filled_on_a_later_run(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    early = copy.deepcopy(load("ons_series_d7g7.json"))
    early["months"].pop()  # the series is not updated yet

    first = ingest_ons(
        engine, cpi_client(early), "UK_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path
    )
    assert first.added == 3 and stored(engine, "UK_CPI")[-1][1] is None

    later = ingest_ons(
        engine, cpi_client(), "UK_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path
    )
    assert (later.added, later.filled) == (0, 1)
    assert stored(engine, "UK_CPI")[-1][1:3] == (Decimal("3.6"), Decimal("3.6"))


def test_labour_figure_is_the_three_months_ending_two_months_before(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    client = FakeOns(load("ons_releases_labour.json"), load("ons_series_mgsx.json"))

    r = ingest_ons(engine, client, "UK_LABOUR", date(2025, 1, 1), date(2026, 12, 18), tmp_path)

    # Real titles vary (no colon, two spaces). The time series release on the same day
    # counts as the same release; regional and other releases do not.
    assert r.releases == 2
    assert stored(engine, "UK_LABOUR") == [
        # January 2025 bulletin: September to November 2024 (row OCT), previous AUG to OCT.
        (datetime(2025, 1, 21, 7, 0, tzinfo=UTC), Decimal("4.4"), Decimal("4.3"), "%", "ons"),
        # December 2026 bulletin: August to October 2026 (row SEP).
        (datetime(2026, 12, 15, 7, 0, tzinfo=UTC), Decimal("5.1"), Decimal("5"), "%", "ons"),
    ]


def test_unknown_event(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    with pytest.raises(ValueError, match="no ONS source"):
        ingest_ons(engine, cpi_client(), "US_CPI", date(2026, 9, 1), date(2026, 12, 18), tmp_path)


@responses.activate
def test_client_with_no_match_in_a_year():
    """As ONS answered on 28 Dec 2026 for the last days of the year."""
    search = f"{BASE_URL}/search/releases"
    responses.get(search, json={"breakdown": {"total": 0}, "releases": None})
    responses.get(search, json={"releases": ["a bulletin"]})
    found = OnsClient().releases("retail sales", date(2026, 12, 28), date(2027, 2, 26), True)
    assert found == {"releases": ["a bulletin"]}


@responses.activate
def test_client_requests():
    responses.get(f"{BASE_URL}/search/releases", json={"releases": ["one a year"]})
    responses.get(f"{BASE_URL}/data", json={"months": []})
    client = OnsClient()

    found = client.releases("retail sales", date(2025, 3, 1), date(2026, 12, 18))
    assert found == {"releases": ["one a year", "one a year"]}
    client.series("/businessindustryandtrade/retailindustry/timeseries/j5ec/drsi")

    search, later, data = (c.request.url for c in responses.calls)
    assert "query=retail+sales" in search and "release-type=type-published" in search
    assert "fromDate=2025-03-01" in search and "toDate=2025-12-31" in search
    assert "fromDate=2026-01-01" in later and "toDate=2026-12-18" in later
    assert "limit=1000" in search
    assert data.endswith(
        "uri=%2Fbusinessindustryandtrade%2Fretailindustry%2Ftimeseries%2Fj5ec%2Fdrsi"
    )
