"""Past forecasts from Finance Calendar and the surprise study (spec section 32). The
payload shape follows its OpenAPI document (ConsensusHistoryPage), read on 27 Dec 2026."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
import responses
from sqlalchemy import insert, select
from typer.testing import CliRunner

from fxlens.cli import app
from fxlens.db.models import Candle, EventOccurrence
from fxlens.domain.backtest import Trade
from fxlens.domain.surprise_study import EXITS, Case, study
from fxlens.ingest_consensus import ingest_consensus
from fxlens.seed import run_seed
from fxlens.sources.financecalendar import BASE_URL, FinanceCalendarClient, FinanceCalendarError
from fxlens.surprise_study import run_study

URL = f"{BASE_URL}/history/consensus"
CPI_AT = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
NFP_AT = datetime(2026, 12, 4, 13, 30, tzinfo=UTC)
NOW = datetime(2026, 12, 27, tzinfo=UTC)


def row(at: str, consensus: str | None, actual: str | None, unit="% m/m", **more) -> dict:
    return {"id": at, "series_code": "x", "release_at_utc": at, "release_date": at[:10],
            "reference_period": "2026-11", "unit": unit, "consensus": consensus,
            "actual": actual, **more}  # fmt: skip


def page(*rows, cursor: str | None = None) -> dict:
    return {"schema_version": 1, "rows": list(rows), "has_more": cursor is not None,
            "next_cursor": cursor}  # fmt: skip


def release(engine, code: str, at: datetime, actual=None, forecast=None, unit="% m/m") -> None:
    with engine.begin() as conn:
        conn.execute(
            insert(EventOccurrence).values(
                event_code=code, release_at_utc=at, actual=actual, forecast=forecast, unit=unit,
                source="test", fetched_at=at,
            )
        )  # fmt: skip


def forecasts(engine, code: str) -> list[D | None]:
    with engine.connect() as conn:
        return list(
            conn.scalars(
                select(EventOccurrence.forecast)
                .where(EventOccurrence.event_code == code)
                .order_by(EventOccurrence.release_at_utc)
            )
        )


def ingest(engine, code: str, tmp_path):
    return ingest_consensus(engine, FinanceCalendarClient("secret"), code, tmp_path)


@responses.activate
def test_fills_stored_releases_over_two_pages(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    release(engine, "US_CPI", CPI_AT - timedelta(days=30), actual=D("0.42"))
    release(engine, "US_CPI", CPI_AT, actual=D("-0.08"))
    first = page(row("2026-11-10T13:30:00Z", "0.3", "0.4"), cursor="abc")
    second = page(
        row("2026-12-10T13:30:00Z", "-0.1", "-0.1"), row("2027-01-13T13:30:00Z", "0", None)
    )
    responses.get(URL, json=first)
    responses.get(URL, json=second)
    r = ingest(engine, "US_CPI", tmp_path)
    assert (r.received, r.filled, r.kept, r.not_stored) == (3, 2, 0, 1)
    assert (r.compared, r.other_actual, r.other_time) == (2, [], [])
    assert forecasts(engine, "US_CPI") == [D("0.3"), D("-0.1")]
    assert "series=us-cpi-mom" in responses.calls[0].request.url
    assert "cursor=abc" in responses.calls[1].request.url
    assert responses.calls[0].request.headers["X-API-Key"] == "secret"
    assert "secret" not in responses.calls[0].request.url
    assert len(list((tmp_path / "financecalendar").iterdir())) == 2


@responses.activate
def test_payrolls_are_stored_in_thousands(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    release(engine, "US_NFP", NFP_AT, actual=D("-6"), unit="change")
    responses.get(URL, json=page(row("2026-12-04T13:30:00Z", "90000", "-6000", unit="jobs")))
    r = ingest(engine, "US_NFP", tmp_path)
    assert forecasts(engine, "US_NFP") == [D("90")]
    assert r.other_actual == []


@responses.activate
def test_job_openings_come_in_millions(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    at = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    release(engine, "US_JOLTS", at, actual=D("7743"), unit="openings")
    # The same figure to the ten thousand is not a difference.
    responses.get(URL, json=page(row("2026-12-01T15:00:00Z", "7.44", "7.744", unit="million")))
    r = ingest(engine, "US_JOLTS", tmp_path)
    assert forecasts(engine, "US_JOLTS") == [D("7440")]
    assert (r.compared, r.other_actual) == (1, [])


@responses.activate
@pytest.mark.parametrize("unit", ["% y/y", "thousand jobs", "index"])
def test_another_unit_stops_before_anything_is_stored(engine, seeds_dir, tmp_path, unit):
    run_seed(engine, seeds_dir)
    release(engine, "US_NFP", NFP_AT, actual=D("-6"), unit="change")
    responses.get(URL, json=page(row("2026-12-04T13:30:00Z", "90", "-6", unit=unit)))
    with pytest.raises(ValueError, match="expected"):
        ingest(engine, "US_NFP", tmp_path)
    assert forecasts(engine, "US_NFP") == [None]


@responses.activate
def test_keeps_our_forecast_and_reports_what_differs(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    release(engine, "US_CPI", CPI_AT - timedelta(days=30), actual=D("0.4"))
    release(engine, "US_CPI", CPI_AT, actual=D("-0.1"), forecast=D("-0.1"))
    responses.get(
        URL,
        json=page(
            row("2026-11-10T15:00:00Z", "0.3", "0.4"),  # 10:00 in New York, not 08:30
            row("2026-12-10T13:30:00Z", "0.0", "-0.2"),
        ),
    )
    r = ingest(engine, "US_CPI", tmp_path)
    assert forecasts(engine, "US_CPI") == [None, D("-0.1")]
    assert (r.filled, r.kept) == (0, 1)
    assert r.other_time == ["2026-11-10 10:00, stored 08:30"]
    assert len(r.kept_different) == len(r.other_actual) == 1


@responses.activate
def test_only_the_advance_gdp_estimate(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    unit = "% q/q annualised"
    responses.get(
        URL,
        json=page(
            row("2026-10-29T12:30:00Z", "2.0", "2.1", unit=unit, stage="advance"),
            row("2026-11-25T13:30:00Z", "2.1", "2.2", unit=unit, stage="second"),
        ),
    )
    assert ingest(engine, "US_GDP", tmp_path).received == 1


@responses.activate
def test_ism_results_are_filled_in_too(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)  # has the ISM dates
    at = ["2026-07-01T14:00:00Z", "2026-10-01T14:00:00Z", "2026-11-02T15:00:00Z"]
    responses.get(
        URL,
        json=page(  # made-up figures, newest first
            row(at[2], None, "50.0", unit="index"),
            row(at[1], "51.0", "52.0", unit="index"),
            row(at[0], "53.0", "54.0", unit="index"),
        ),
    )
    r = ingest(engine, "US_ISM_MFG", tmp_path)
    assert (r.received, r.actuals, r.filled) == (3, 3, 2)
    query = (
        select(
            EventOccurrence.actual, EventOccurrence.previous, EventOccurrence.forecast,
            EventOccurrence.unit,
        )
        .where(EventOccurrence.event_code == "US_ISM_MFG", EventOccurrence.actual.is_not(None))
        .order_by(EventOccurrence.release_at_utc)
    )  # fmt: skip
    expected = [
        (D("54.0"), None, D("53.0"), "index"),
        (D("52.0"), None, D("51.0"), "index"),  # the month before is missing
        (D("50.0"), D("52.0"), None, "index"),
    ]
    with engine.connect() as conn:
        assert [tuple(x) for x in conn.execute(query)] == expected
    assert ingest(engine, "US_ISM_MFG", tmp_path).actuals == 0  # again changes nothing
    run_seed(engine, seeds_dir)  # nor does a new seed
    with engine.connect() as conn:
        assert [tuple(x) for x in conn.execute(query)] == expected


@responses.activate
def test_michigan_keeps_the_preliminary_reading_only(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    responses.get(
        URL,
        json=page(  # made-up figures: the final reading of November, then December's two
            row("2026-11-20T15:00:00Z", "61.0", "62.0", unit="index"),
            row("2026-12-04T15:00:00Z", "63.0", "64.0", unit="index"),
            row("2026-12-18T15:00:00Z", "64.0", "65.0", unit="index"),
        ),
    )
    r = ingest(engine, "US_UMICH", tmp_path)
    assert (r.received, r.actuals, r.filled, r.not_stored, r.other_time) == (3, 1, 1, 2, [])
    query = select(
        EventOccurrence.actual, EventOccurrence.previous, EventOccurrence.forecast
    ).where(EventOccurrence.event_code == "US_UMICH", EventOccurrence.actual.is_not(None))
    with engine.connect() as conn:  # previous is the final reading of the month before
        assert conn.execute(query).all() == [(D("64.0"), D("62.0"), D("63.0"))]


@responses.activate
def test_a_refusal_shows_its_reason(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    responses.get(URL, status=402, json={"error": "Paid activation is required"})
    with pytest.raises(FinanceCalendarError, match="402.*Paid activation"):
        ingest(engine, "US_CPI", tmp_path)


def test_unknown_event(engine, tmp_path):
    with pytest.raises(ValueError, match="UK_CPI"):
        ingest(engine, "UK_CPI", tmp_path)


# ---- the study ---------------------------------------------------------------------


def candles(engine, t0: datetime, after: list[tuple[int, str]], spread="0.0002") -> None:
    """M1 candles from T-10 to T+60: 1.3000 until T, then each (minute, price) from there on."""
    half = D(spread) / 2
    rows = []
    for m in range(-10, 61):
        price = D("1.3000")
        for start, level in after:
            if m >= start:
                price = D(level)
        rows.append(
            {"instrument": "GBP_USD", "granularity": "M1", "ts_utc": t0 + timedelta(minutes=m),
             "o": price, "h": price, "l": price, "c": price, "bid_c": price - half,
             "ask_c": price + half, "volume": 1, "complete": True, "source": "test"}
        )  # fmt: skip
    with engine.begin() as conn:
        conn.execute(insert(Candle), rows)


def test_study_finds_a_planted_effect(engine, seeds_dir):
    """Above forecast pushes the pair down 10 pips at once and 10 more later, and below
    forecast up. After a 2 pip spread, following it from T+1 earns 8."""
    run_seed(engine, seeds_dir)
    for month in range(6):
        t0 = CPI_AT - timedelta(days=30 * month)
        up = month % 2 == 0
        release(engine, "US_CPI", t0, actual=D("0.42") if up else D("0.18"), forecast=D("0.3"))
        candles(engine, t0, [(0, "1.2990" if up else "1.3010"), (10, "1.2980" if up else "1.3020")])
    s, no_prices = run_study(engine, "US_CPI", "GBP_USD", NOW)
    assert (s.releases, s.no_surprise, no_prices) == (6, 0, 0)
    assert s.corr_t1 == s.corr_t60 == 1.0
    everything = s.groups[0]
    assert everything.right_t1 == everything.right_t60 == (6, 6)
    assert [everything.trades[x].mean_net for x in EXITS] == [D("8.0"), D("8.0")]


def test_study_leaves_out_what_it_cannot_use(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    release(engine, "US_CPI", CPI_AT, actual=D("0.27"), forecast=D("0.3"))  # 0.3 as published
    candles(engine, CPI_AT, [(0, "1.2990")])
    release(engine, "US_CPI", CPI_AT - timedelta(days=30), actual=D("0.4"), forecast=D("0.3"))
    release(engine, "US_CPI", CPI_AT - timedelta(days=60), actual=D("0.4"))  # no forecast
    s, no_prices = run_study(engine, "US_CPI", "GBP_USD", NOW)
    assert (s.releases, s.no_surprise, no_prices, s.groups) == (1, 1, 1, [])


def test_larger_half_and_halves_by_date():
    def case(day: int, surprise: str) -> Case:
        t = Trade(CPI_AT, "long", None, D(1), D(1), D("3.0"), D("2.0"), None)
        at = CPI_AT + timedelta(days=day)
        return Case(at, D(surprise), D(-1), D(1), {x: t for x in EXITS})

    s = study([case(4, "0.3"), case(1, "0.1"), case(2, "-0.1"), case(3, "0.2"), case(5, "0")])
    assert (s.releases, s.no_surprise, s.big) == (5, 1, D("0.15"))
    assert [g.releases for g in s.groups] == [4, 2, 2, 2]
    assert s.groups[0].right_t1 == (3, 4)
    assert s.groups[2].right_t60 == (1, 2)


@responses.activate
def test_cli(engine, seeds_dir, tmp_path, monkeypatch):
    run_seed(engine, seeds_dir)
    release(engine, "US_CPI", CPI_AT, actual=D("0.4"))
    candles(engine, CPI_AT, [(0, "1.2990")])
    monkeypatch.setattr("fxlens.cli.make_engine", lambda url: engine)
    monkeypatch.setattr("fxlens.cli.raw_data_dir", lambda: tmp_path)
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.setenv("FINANCE_CALENDAR_API_KEY", "secret")
    responses.get(URL, json=page(row("2026-12-10T13:30:00Z", "0.3", "0.4")))
    out = CliRunner().invoke(app, ["ingest", "consensus", "--event", "US_CPI"])
    assert out.exit_code == 0, out.output
    assert "1 past forecasts from 2026-12-10 to 2026-12-10. 1 filled in" in out.output
    out = CliRunner().invoke(app, ["study", "surprises"])
    assert out.exit_code == 0, out.output
    assert "US_CPI, GBP_USD: 1 releases with a forecast and prices" in out.output
    assert "Every surprise" in out.output
