import csv
import shutil
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import insert, select

from fxlens.db.models import EventDefinition, EventOccurrence, ReactionMetric
from fxlens.domain.calendar import FF_TITLES
from fxlens.seed import DATE_FILES, run_seed


def _rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_seed_is_idempotent(engine, seeds_dir):
    first = run_seed(engine, seeds_dir)
    second = run_seed(engine, seeds_dir)
    assert first == second
    assert first.event_definitions == 19
    assert first.event_occurrences == sum(
        len(_rows(seeds_dir / filename)) for filename in DATE_FILES.values()
    )


def test_seed_converts_local_times_to_utc(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.connect() as conn:
        times = {
            (code, ts.replace(tzinfo=None))
            for code, ts in conn.execute(
                select(EventOccurrence.event_code, EventOccurrence.release_at_utc)
            )
        }
    # FOMC at 14:00 New York: 19:00 UTC in winter, 18:00 UTC in summer time.
    assert ("US_FOMC", datetime(2026, 12, 9, 19, 0)) in times
    assert ("US_FOMC", datetime(2026, 3, 18, 18, 0)) in times
    # Three weeks later the minutes, also at 14:00 New York.
    assert ("US_FOMC_MIN", datetime(2026, 12, 30, 19, 0)) in times
    assert ("US_FOMC_MIN", datetime(2026, 4, 8, 18, 0)) in times
    # BoE at 12:00 London, and the one-off 12:02 on 8 May 2025 (BST).
    assert ("UK_BOE", datetime(2026, 12, 17, 12, 0)) in times
    assert ("UK_BOE", datetime(2025, 5, 8, 11, 2)) in times
    assert ("UK_BOE", datetime(2020, 11, 5, 7, 0)) in times  # moved to 07:00


def test_seed_updates_changed_definitions(engine, seeds_dir, tmp_path):
    copy = tmp_path / "seeds"
    shutil.copytree(seeds_dir, copy)
    run_seed(engine, copy)

    path = copy / "event_definitions.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Retail Sales", "Retail sales"))
    run_seed(engine, copy)

    with engine.connect() as conn:
        name = conn.scalar(select(EventDefinition.name).where(EventDefinition.code == "US_RETAIL"))
    assert name == "Retail sales"


def test_seed_removes_a_future_date_that_left_its_file(engine, seeds_dir, tmp_path):
    copy = tmp_path / "seeds"
    shutil.copytree(seeds_dir, copy)
    path = copy / "fomc_dates.csv"
    original = path.read_text(encoding="utf-8")
    path.write_text(original + "2099-01-07,,tentative,\n2020-01-08,,scheduled,\n")
    before = run_seed(engine, copy)
    path.write_text(original)
    after = run_seed(engine, copy)

    assert before.event_occurrences - after.event_occurrences == 1
    with engine.connect() as conn:
        years = {t.year for t in conn.scalars(select(EventOccurrence.release_at_utc))}
    assert 2099 not in years  # moved or cancelled
    assert 2020 in years  # past releases stay


def test_seed_moves_a_release_stored_at_the_usual_time(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    wrong = datetime(2025, 4, 30, 12, 30, tzinfo=UTC)  # BEA published at 10:00, not 08:30
    right = datetime(2025, 4, 30, 14, 0, tzinfo=UTC)
    with engine.begin() as conn:
        occ = conn.execute(
            insert(EventOccurrence)
            .values(event_code="US_PCE", release_at_utc=wrong, source="fred", fetched_at=wrong)
            .returning(EventOccurrence.id)
        ).scalar_one()
        conn.execute(
            insert(ReactionMetric).values(
                occurrence_id=occ, instrument="GBP_USD", pips_t60=5, computed_at=wrong
            )
        )
    run_seed(engine, seeds_dir)
    run_seed(engine, seeds_dir)
    query = select(EventOccurrence).where(EventOccurrence.event_code == "US_PCE")
    with engine.connect() as conn:
        rows = conn.execute(query).all()
        assert [(r.id, r.release_at_utc.replace(tzinfo=UTC)) for r in rows] == [(occ, right)]
        assert conn.scalar(select(ReactionMetric.occurrence_id)) is None


def test_minutes_follow_each_decision_by_three_weeks(seeds_dir):
    decisions = [date.fromisoformat(r["date"]) for r in _rows(seeds_dir / "fomc_dates.csv")]
    minutes = [date.fromisoformat(r["date"]) for r in _rows(seeds_dir / "fomc_minutes_dates.csv")]
    # Moved because three weeks later was a public holiday or its week.
    moved = {
        date(2018, 7, 4): date(2018, 7, 5),
        date(2020, 1, 1): date(2020, 1, 3),
        date(2020, 11, 26): date(2020, 11, 25),
        date(2023, 11, 22): date(2023, 11, 21),
        date(2024, 11, 28): date(2024, 11, 26),
        date(2025, 12, 31): date(2025, 12, 30),
    }
    # Minutes of the December 2016 meeting, from before our dates start, and of the
    # unscheduled one of 15 March 2020, which is not a dated decision here.
    others = {date(2017, 1, 4), date(2020, 4, 8)}
    three_weeks = [d + timedelta(days=21) for d in decisions]
    assert set(minutes) == {moved.get(d, d) for d in three_weeks} | others


def test_seed_files_are_consistent(seeds_dir):
    definitions = _rows(seeds_dir / "event_definitions.csv")
    codes = [d["code"] for d in definitions]
    assert len(codes) == len(set(codes))
    assert set(FF_TITLES.values()) == set(codes)  # every event has its calendar lines
    for d in definitions:
        ZoneInfo(d["release_tz"])  # raises if the zone name is wrong
        assert d["time_verified"] in {"true", "false"}

    days = {
        filename: [date.fromisoformat(r["date"]) for r in _rows(seeds_dir / filename)]
        for filename in DATE_FILES.values()
    }
    for filename, listed in days.items():
        assert listed == sorted(set(listed)), filename
        assert all(d.weekday() < 5 for d in listed), filename
    # FOMC statements come out on Wednesdays, or on Thursday in the week of a US election.
    # BoE decisions come out on Thursdays.
    not_wednesday = [d for d in days["fomc_dates.csv"] if d.weekday() != 2]
    assert not_wednesday == [date(2018, 11, 8), date(2020, 11, 5), date(2024, 11, 7)]
    assert all(d.weekday() == 3 for d in days["boe_mpc_dates.csv"])
    # Michigan's first reading comes on a Friday, or the day before Good Friday.
    michigan = days["michigan_sentiment_dates.csv"]
    not_friday = [d for d in michigan if d.weekday() != 4]
    assert not_friday == [date(2017, 4, 13), date(2020, 4, 9), date(2022, 4, 14)]
    # The Conference Board publishes on the last Tuesday, except around Christmas.
    board = [d for d in days["consumer_confidence_dates.csv"] if d.month != 12]
    assert all(d.weekday() == 1 and (d + timedelta(days=7)).month != d.month for d in board)
    # The surveys come out once a month.
    for filename in (
        "ism_manufacturing_dates.csv",
        "ism_services_dates.csv",
        "michigan_sentiment_dates.csv",
        "consumer_confidence_dates.csv",
    ):
        months = [(d.year, d.month) for d in days[filename]]
        assert months == [(y, m) for y in range(2017, 2028) for m in range(1, 13)]
