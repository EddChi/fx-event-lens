"""Forecasts copied from stored calendar snapshots onto releases. No network."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import insert, select

from fxlens.db.models import CalendarSnapshot, EventOccurrence
from fxlens.domain.calendar import headline_code, parse_figure
from fxlens.domain.transforms import published, surprise
from fxlens.forecasts import compute_forecasts
from fxlens.seed import run_seed

CPI_AT = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)  # 08:30 New York


def line(title: str, forecast: str, at: str = "2026-12-10T08:30:00-05:00", ccy: str = "USD"):
    return {"title": title, "country": ccy, "date": at, "impact": "High", "forecast": forecast,
            "previous": ""}  # fmt: skip


def snapshot(engine, fetched_at: datetime, rows: list[dict]) -> None:
    with engine.begin() as conn:
        conn.execute(insert(CalendarSnapshot).values(fetched_at=fetched_at, raw_json=rows))


def release(engine, code: str, at: datetime) -> None:
    with engine.begin() as conn:
        conn.execute(
            insert(EventOccurrence).values(
                event_code=code, release_at_utc=at, source="test", fetched_at=at
            )
        )


def forecast_of(engine, code: str, at: datetime) -> Decimal | None:
    with engine.connect() as conn:
        value = conn.scalar(
            select(EventOccurrence.forecast).where(
                EventOccurrence.event_code == code, EventOccurrence.release_at_utc == at
            )
        )
    return None if value is None else Decimal(value).normalize()


def test_parse_figure():
    assert parse_figure("0.3%") == Decimal("0.3")
    assert parse_figure("-0.1%") == Decimal("-0.1")
    assert parse_figure("50K") == Decimal("50")  # payrolls are stored in thousands
    assert parse_figure("1.2M") == Decimal("1200")
    assert parse_figure("4.25%") == Decimal("4.25")
    for text in ("", "5-0-4", "<0.1%", "n/a"):
        assert parse_figure(text) is None


def test_headline_line_only():
    assert headline_code("USD", "CPI m/m") == "US_CPI"
    assert headline_code("USD", "Core CPI m/m") is None  # same event, but not the stored figure
    assert headline_code("GBP", "CPI y/y") == "UK_CPI"


def test_surprise_uses_the_published_figure():
    # FRED index levels give 0.27; BLS publishes 0.3, which met a 0.3 forecast.
    assert published(Decimal("0.27"), "% m/m") == Decimal("0.3")
    assert surprise(Decimal("0.27"), Decimal("0.3"), "% m/m") == 0
    assert surprise(Decimal("0.44"), Decimal("0.3"), "% m/m") == Decimal("0.1")
    assert surprise(Decimal("64.4"), Decimal("50"), "change") == Decimal("14")
    assert surprise(None, Decimal("0.3"), "% m/m") is None
    assert surprise(Decimal("0.3"), None, "% m/m") is None


def test_newest_snapshot_before_the_release_wins(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    release(engine, "US_CPI", CPI_AT)
    snapshot(engine, CPI_AT - timedelta(days=3), [line("CPI m/m", "0.2%")])
    later = [line("CPI m/m", "0.3%"), line("Core CPI m/m", "0.4%")]
    snapshot(engine, CPI_AT - timedelta(hours=5), later)
    snapshot(engine, CPI_AT + timedelta(hours=1), [line("CPI m/m", "9.9%")])  # after: ignored

    r = compute_forecasts(engine)

    assert (r.found, r.updated, r.no_release) == (1, 1, 0)
    assert forecast_of(engine, "US_CPI", CPI_AT) == Decimal("0.3")
    # A second run changes nothing.
    assert compute_forecasts(engine).updated == 0


def test_forecast_waits_for_the_release_row(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    snapshot(engine, CPI_AT - timedelta(days=1), [line("CPI m/m", "0.3%")])

    assert compute_forecasts(engine).no_release == 1

    release(engine, "US_CPI", CPI_AT)  # FRED adds the release after it happens
    assert compute_forecasts(engine).updated == 1
    assert forecast_of(engine, "US_CPI", CPI_AT) == Decimal("0.3")


def test_seeded_rate_decision_gets_its_forecast(engine, seeds_dir):
    run_seed(engine, seeds_dir)  # BoE dates come from the seed
    boe = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    row = line("Official Bank Rate", "4.25%", at="2026-12-17T07:00:00-05:00", ccy="GBP")
    snapshot(engine, boe - timedelta(days=2), [row, line("Unknown thing", "1.0%")])

    compute_forecasts(engine)

    assert forecast_of(engine, "UK_BOE", boe) == Decimal("4.25")
