from datetime import UTC, datetime, time, timedelta
from decimal import Decimal as D

from sqlalchemy import func, insert, select
from typer.testing import CliRunner

from fxlens.cli import app
from fxlens.compute_reactions import compute_reactions
from fxlens.db.models import Candle, EventDefinition, EventOccurrence, ReactionMetric

T = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def setup_db(engine, candles=True):
    with engine.begin() as conn:
        conn.execute(
            insert(EventDefinition).values(
                code="US_CPI",
                name="US CPI",
                currency="USD",
                impact="high",
                release_time_local=time(8, 30),
                release_tz="America/New_York",
            )
        )
        for release in (T - timedelta(days=30), T, NOW + timedelta(days=30)):
            conn.execute(
                insert(EventOccurrence).values(
                    event_code="US_CPI", release_at_utc=release, source="test", fetched_at=NOW
                )
            )
        if candles:
            rows = []
            for i in range(-30, 121):
                ts = T + timedelta(minutes=i)
                c = D("1.30000") + D("0.00010") * max(i, 0)  # flat, then +1 pip a minute
                rows.append(
                    dict(
                        instrument="GBP_USD",
                        granularity="M1",
                        ts_utc=ts,
                        o=c,
                        h=c,
                        l=c,
                        c=c,
                        bid_c=c,
                        ask_c=c,
                        volume=1,
                        complete=True,
                        source="test",
                    )
                )
            rows[-1]["complete"] = False
            conn.execute(insert(Candle), rows)


def count(engine) -> int:
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(ReactionMetric))


def test_compute_stores_one_row_per_past_release_with_candles(engine):
    setup_db(engine)
    results = compute_reactions(engine, "US_CPI", "GBP_USD", now=NOW)
    assert [r.release_at_utc for r in results] == [T - timedelta(days=30), T]
    assert results[0].reaction is None  # no candles: skipped, not stored
    r = results[1].reaction
    assert (r.pips_t1, r.pips_t5, r.pips_t15, r.pips_t60) == (
        D("0.0"),
        D("4.0"),
        D("14.0"),
        D("59.0"),
    )
    assert (r.max_up_60, r.max_down_60, r.range_60) == (D("59.0"), D("0.0"), D("59.0"))
    assert count(engine) == 1


def test_compute_twice_gives_same_rows(engine):
    setup_db(engine)
    compute_reactions(engine, "US_CPI", "GBP_USD", now=NOW)
    compute_reactions(engine, "US_CPI", "GBP_USD", now=NOW + timedelta(hours=1))
    assert count(engine) == 1
    with engine.connect() as conn:
        row = conn.execute(select(ReactionMetric)).one()
    assert row.pips_t60 == D("59.0")
    assert row.computed_at.replace(tzinfo=UTC) == NOW + timedelta(hours=1)


def test_release_still_inside_its_hour_is_skipped(engine):
    setup_db(engine)
    results = compute_reactions(engine, "US_CPI", "GBP_USD", now=T + timedelta(minutes=59))
    assert [r.release_at_utc for r in results] == [T - timedelta(days=30)]


def test_cli_prints_table(engine, monkeypatch):
    setup_db(engine)
    monkeypatch.setenv("DATABASE_URL", engine.url.render_as_string(hide_password=False))
    result = CliRunner(env={"COLUMNS": "200"}).invoke(
        app, ["compute", "reactions", "--event", "US_CPI"]
    )
    assert result.exit_code == 0, result.output
    assert "US_CPI GBP_USD: 1 releases computed" in result.output
    assert "2026-12-10 13:30  1.30000   +0.0   +4.0  +14.0  +59.0  +59.0   +0.0   59.0" in (
        result.output
    )
    assert "no candles, run `fxlens ingest prices --event US_CPI`" in result.output
