"""`fxlens update` with fake vendor clients (no network)."""

import json
import re
import shutil
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import requests
from sqlalchemy import delete, func, select, update
from typer.testing import CliRunner

from fxlens.cli import app
from fxlens.db.models import Candle, EventDefinition, EventOccurrence, IngestRun, ReactionMetric
from fxlens.db.runs import record_run
from fxlens.ingest_prices import store_chunks
from fxlens.outlook import OutlookFigures
from fxlens.seed import DATE_FILES, run_seed
from fxlens.sources.forexfactory import FeedBlocked
from fxlens.sources.oanda import CandleRequest, format_oanda_time
from fxlens.sources.ons import ONS_EVENTS
from fxlens.update import history_start, needs_fetch, run_update

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
FEED = (Path(__file__).parent / "fixtures" / "ff_calendar_thisweek.json").read_text()


@pytest.fixture
def seeds_dir(seeds_dir, tmp_path_factory):
    """The real seeds without the dates before 2025: each one is a price window for every pair,
    and the older ones would only make these tests slow."""
    copy = tmp_path_factory.mktemp("recent") / "seeds"
    shutil.copytree(seeds_dir, copy)
    for path in (copy / name for name in DATE_FILES.values()):
        header, *rows = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join([header, *(r for r in rows if r >= "2025")]) + "\n")
    return copy


class FakeOanda:
    def __init__(self):
        self.requests = 0
        self._lock = threading.Lock()  # update fetches windows from several threads

    def fetch_range(self, req: CandleRequest):
        with self._lock:
            self.requests += 1
        candles, t = [], req.start
        while t < req.end:
            px = {"o": "1.30000", "h": "1.30010", "l": "1.29990", "c": "1.30000"}
            candles.append(
                {"complete": True, "volume": 3, "time": format_oanda_time(t),
                 "mid": px, "bid": px, "ask": px}
            )  # fmt: skip
            t += timedelta(minutes=1)
        yield (
            req,
            {"instrument": req.instrument, "granularity": req.granularity, "candles": candles},
        )


class FakeFinnhub:
    def news(self, category="forex", min_id=0):
        return [{"id": 1, "datetime": 1797232566, "headline": f"{category} headline"}]


class FakeFred:
    """CPI only: three releases, each adding a month."""

    def release_dates(self, release_id, start, end):
        dates = ["2026-10-15", "2026-11-10", "2026-12-10"] if release_id == 10 else []
        return {"release_dates": [{"release_id": release_id, "date": d} for d in dates]}

    def scheduled_dates(self, release_id, start):
        dates = ["2026-12-10", "2027-01-13", "2027-06-10"] if release_id == 10 else []
        return {"release_dates": [{"release_id": release_id, "date": d} for d in dates]}

    def vintages(self, series_id, start, end, observation_start):
        if series_id != "CPIAUCSL":
            return {"observations": []}
        levels = [
            ("2026-08-01", "2026-09-11", "321.0"),
            ("2026-09-01", "2026-10-15", "322.0"),
            ("2026-10-01", "2026-11-10", "322.966"),
            ("2026-11-01", "2026-12-10", "323.9"),
        ]
        rows = [
            {"realtime_start": max(pub, start.isoformat()), "realtime_end": "9999-12-31",
             "date": m, "value": v}
            for m, pub, v in levels
            if pub <= end.isoformat()
        ]  # fmt: skip
        return {"observations": rows}


class FakeOns:
    """No UK bulletins in the past period, so the UK step runs but adds nothing. One coming
    release for each event."""

    def releases(self, query, since, until, upcoming=False):
        event = next(e for e in ONS_EVENTS.values() if e.query == query)
        coming = {"title": f"{event.titles[0]}: December 2026", "release_date": "2027-01-20T07:00Z"}
        return {"releases": [{"description": coming}] if upcoming else []}

    def series(self, uri):
        return {"months": []}


class FakeOutlook:
    """Nothing to say: the outlook has its own tests."""

    def figures(self):
        flat = {date(y, m, 1): 2.0 for y in range(2020, 2027) for m in range(1, 13)}
        return OutlookFigures(flat, flat, flat, flat)

    def rates(self, since, until):
        return {}


def count(engine, model):
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(model))


def run(engine, tmp_path, now=NOW, **clients):
    args = dict(
        fetch_calendar=lambda: FEED,
        finnhub=FakeFinnhub(),
        fred=FakeFred(),
        oanda=FakeOanda(),
        ons=FakeOns(),
        outlook=FakeOutlook(),
        minutes=lambda _market, _start, _end: [],
    )
    args.update(clients)
    return run_update(engine, tmp_path, now=now, **args)


def test_full_update_then_nothing_new(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    oanda = FakeOanda()
    results = run(engine, tmp_path, oanda=oanda)
    assert [(r.step, r.ok) for r in results] == [
        ("calendar", True), ("news", True), ("history", True), ("uk history", True),
        ("forecasts", True), ("schedule", True), ("prices", True), ("reactions", True),
        ("sentiment", True), ("paper", True), ("outlook", True),
        ("spikes", True), ("trade rates", True),
    ]  # fmt: skip
    assert results[9].message == "0 release(s) recorded"
    assert results[8].message == "skipped: optional install not present"
    first_fetches = oanda.requests
    assert first_fetches > 30  # past FOMC and BoE decisions from the seeds, plus 3 CPI
    assert results[5].message == (
        "future releases stored: US_ADP 2, US_CLAIMS 6, US_CPI 1, US_GDP 1, US_JOLTS 2, "
        "US_NFP 2, US_PCE 1, US_PPI 1, US_RETAIL 1, UK_CPI 1, UK_LABOUR 1, UK_GDP 1, UK_RETAIL 1"
    )
    assert results[6].message == f"{first_fetches} release window(s) fetched"
    assert "US_CPI 3" in results[2].message
    # The canned feed has the 17 Dec BoE rate (seeded, so stored), a FOMC line on a date with
    # no seeded meeting, and jobless claims, which the fake FRED does not have.
    assert results[3].message == "releases stored: UK_CPI 0, UK_LABOUR 0, UK_GDP 0, UK_RETAIL 0"
    assert results[4].message == "3 releases with a forecast, 1 updated, 2 not stored yet"
    assert count(engine, ReactionMetric) == first_fetches
    with engine.connect() as conn:
        by_pair = dict(
            conn.execute(
                select(ReactionMetric.instrument, func.count()).group_by(ReactionMetric.instrument)
            ).all()
        )
        boe_on_eurusd = conn.scalar(
            select(func.count())
            .select_from(ReactionMetric)
            .join(EventOccurrence, EventOccurrence.id == ReactionMetric.occurrence_id)
            .where(EventOccurrence.event_code == "UK_BOE", ReactionMetric.instrument == "EUR_USD")
        )
    # EUR/USD follows the US events only, so it has the BoE decisions fewer.
    assert by_pair["GBP_USD"] - by_pair["EUR_USD"] == 15
    assert boe_on_eurusd == 0
    assert "GBP_USD: UK_BOE 15" in results[7].message
    assert "EUR_USD: US_CB_CONF 23, US_CPI 3, US_FOMC 16" in results[7].message

    later = FakeOanda()
    again = run(engine, tmp_path, oanda=later, now=NOW + timedelta(hours=6))
    assert all(r.ok for r in again[1:])  # calendar may be refused by the 5 minute guard: it is not
    assert later.requests == 0
    assert again[6].message == "0 release window(s) fetched"
    assert count(engine, ReactionMetric) == first_fetches

    with engine.connect() as conn:
        commands = set(conn.scalars(select(IngestRun.command)))
    assert commands == {
        "ingest calendar", "ingest news", "ingest history", "ingest prices",
        "ingest ons", "ingest schedule", "compute forecasts", "compute reactions",
        "paper trading", "ingest outlook", "spike trades", "trade rates", "update",
    }  # fmt: skip


def test_failed_steps_do_not_stop_the_rest(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)

    def blocked():
        raise FeedBlocked("Forex Factory did not return JSON")

    class DownFred(FakeFred):
        def release_dates(self, *args):
            raise requests.ConnectionError("FRED unreachable")

    results = run(engine, tmp_path, fetch_calendar=blocked, finnhub=None, fred=DownFred())
    status = {r.step: (r.ok, r.message) for r in results}
    assert status["calendar"] == (False, "Forex Factory did not return JSON")
    assert status["news"] == (False, "skipped: FINNHUB_API_KEY is not set")
    assert status["history"] == (False, "FRED unreachable")
    assert status["prices"][0] and status["reactions"][0]
    with engine.connect() as conn:
        summary = conn.scalar(select(IngestRun.summary).where(IngestRun.command == "update"))
    assert (
        summary == "calendar FAILED; news FAILED; history FAILED; uk history ok; forecasts ok; "
        "schedule ok; prices ok; "
        "reactions ok; "
        "sentiment ok; paper ok; outlook ok; spikes ok; "
        "trade rates ok"
    )


def test_schedule_step_fails_when_an_event_has_no_dates(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    later = datetime(2028, 1, 3, 12, 0, tzinfo=UTC)  # after the last date in the seed file
    step = next(r for r in run(engine, tmp_path, now=later) if r.step == "schedule")
    assert not step.ok
    assert step.message.startswith("no dates for US_ADP, US_CLAIMS, US_CPI,")
    assert "seeds/README.md" in step.message


def test_an_odd_answer_from_the_ons_does_not_stop_the_other_steps(
    engine, seeds_dir, tmp_path, monkeypatch
):
    run_seed(engine, seeds_dir)
    monkeypatch.setattr(FakeOns, "releases", lambda *a, **k: {"releases": None})
    ok = {r.step: r.ok for r in run(engine, tmp_path)}
    assert not ok["uk history"] and not ok["schedule"]
    assert ok["prices"] and ok["reactions"]


def test_uk_event_missing_from_an_older_seed_is_skipped(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(delete(EventDefinition).where(EventDefinition.code == "UK_RETAIL"))
    results = run(engine, tmp_path)
    uk = next(r for r in results if r.step == "uk history")
    assert uk.ok
    assert uk.message.endswith("UK_RETAIL skipped (run `fxlens seed`)")


def test_needs_fetch(engine, tmp_path, seeds_dir):
    run_seed(engine, seeds_dir)
    t = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)
    req = CandleRequest("GBP_USD", "M1", t - timedelta(minutes=31), t + timedelta(minutes=121))
    assert needs_fetch(engine, req)
    run(engine, tmp_path, fred=None)
    assert not needs_fetch(engine, req)
    with engine.begin() as conn:
        conn.execute(update(Candle).where(Candle.ts_utc == t).values(complete=False))
    assert needs_fetch(engine, req)


def test_needs_fetch_partly_covered_window(engine, tmp_path, seeds_dir):
    """A window that holds only another release's candles is still fetched."""
    run_seed(engine, seeds_dir)
    t = datetime(2026, 12, 9, 19, 0, tzinfo=UTC)
    req = CandleRequest("GBP_USD", "M1", t - timedelta(minutes=31), t + timedelta(minutes=121))
    run(engine, tmp_path, fred=None)
    assert not needs_fetch(engine, req)
    # Drop the last hour, as if only an earlier, overlapping window had been fetched.
    with engine.begin() as conn:
        conn.execute(delete(Candle).where(Candle.ts_utc >= t + timedelta(minutes=60)))
    assert needs_fetch(engine, req)
    run(engine, tmp_path, fred=None)
    assert not needs_fetch(engine, req)
    # And the same for a missing start.
    with engine.begin() as conn:
        conn.execute(delete(Candle).where(Candle.ts_utc < t))
    assert needs_fetch(engine, req)


def test_history_start(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    assert history_start(engine, "US_CPI") == date(2025, 1, 1)
    run(engine, tmp_path)
    assert history_start(engine, "US_CPI") == date(2026, 10, 31)  # 10 Dec minus 40 days


def test_cli_exit_code(monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from fxlens.cli import app
    from fxlens.db.models import Base

    url = f"sqlite:///{tmp_path / 't.db'}"
    Base.metadata.create_all(create_engine(url))
    monkeypatch.setenv("DATABASE_URL", url)
    for key in ("FINNHUB_API_KEY", "FRED_API_KEY", "OANDA_API_TOKEN"):
        monkeypatch.setenv(key, "")
    monkeypatch.setattr("fxlens.cli.fetch_this_week", lambda: json.dumps([]))
    monkeypatch.setattr("fxlens.cli.raw_data_dir", lambda: tmp_path / "raw")
    result = CliRunner(env={"COLUMNS": "200"}).invoke(app, ["update"])
    assert result.exit_code == 1
    assert "calendar   ok" in result.output
    assert re.search(r"news +FAILED +\d+\.\d s  skipped: FINNHUB_API_KEY is not set", result.output)
    assert "total " in result.output


def test_a_failed_window_is_not_settled_by_the_candles_of_another(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    day = date(2026, 3, 18)  # an FOMC decision at 18:00 UTC
    at = datetime(2026, 3, 18, 18, 0, tzinfo=UTC)

    class FlakyOanda(FakeOanda):
        def fetch_range(self, req):
            if req.start.date() == day and req.instrument == "GBP_USD":
                raise requests.HTTPError("504 Server Error: Gateway Timeout")
            yield from super().fetch_range(req)

    # Half an hour of prices, as another release of that day could have left them.
    part = CandleRequest("GBP_USD", "M1", at - timedelta(minutes=10), at + timedelta(minutes=30))
    store_chunks(engine, part, FakeOanda().fetch_range(part), tmp_path)

    def stored() -> list:
        with engine.connect() as conn:
            return conn.execute(
                select(ReactionMetric.pips_t60)
                .join(EventOccurrence, EventOccurrence.id == ReactionMetric.occurrence_id)
                .where(EventOccurrence.release_at_utc == at, ReactionMetric.instrument == "GBP_USD")
            ).all()

    run(engine, tmp_path, oanda=FlakyOanda())
    assert stored() == []
    run(engine, tmp_path, now=NOW + timedelta(hours=6))
    assert [t60 for (t60,) in stored()] == [0]


def test_one_failing_window_does_not_stop_the_others(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    bad_day = date(2026, 3, 18)  # an FOMC decision

    class FlakyOanda(FakeOanda):
        def fetch_range(self, req):
            if req.start.date() == bad_day and req.instrument == "GBP_USD":
                raise requests.HTTPError("504 Server Error: Gateway Timeout")
            yield from super().fetch_range(req)

    oanda = FlakyOanda()
    results = run(engine, tmp_path, oanda=oanda)
    prices = next(r for r in results if r.step == "prices")
    assert not prices.ok
    assert f"{oanda.requests} release window(s) fetched, 1 failed" in prices.message
    assert "GBP_USD US_FOMC 2026-03-18" in prices.message
    assert results[-1].ok  # reactions still computed

    retry = FakeOanda()
    again = run(engine, tmp_path, oanda=retry, now=NOW + timedelta(hours=6))
    assert retry.requests == 1  # only the window that failed
    assert next(r for r in again if r.step == "prices").ok


def test_calendar_fetched_minutes_ago_is_not_a_failure(engine, seeds_dir, tmp_path):
    run_seed(engine, seeds_dir)
    run(engine, tmp_path)
    results = run(engine, tmp_path, now=NOW + timedelta(minutes=2))
    calendar = results[0]
    assert calendar.ok and calendar.message.startswith("skipped: Last fetch was at")


def test_update_status_fails_when_updates_stop(engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", engine.url.render_as_string(hide_password=False))
    run = CliRunner()
    assert run.invoke(app, ["update-status"]).exit_code == 1  # never ran
    record_run(engine, "update", "", datetime.now(UTC) - timedelta(hours=13))
    assert run.invoke(app, ["update-status"]).exit_code == 0
    assert run.invoke(app, ["update-status", "--max-age", "12"]).exit_code == 1
