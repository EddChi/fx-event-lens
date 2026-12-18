import csv
import shutil
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from fxlens.db.models import EventDefinition, EventOccurrence
from fxlens.seed import run_seed


def _rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_seed_is_idempotent(engine, seeds_dir):
    first = run_seed(engine, seeds_dir)
    second = run_seed(engine, seeds_dir)
    assert first == second
    assert first.event_definitions == 11
    assert first.event_occurrences == len(_rows(seeds_dir / "fomc_dates.csv")) + len(
        _rows(seeds_dir / "boe_mpc_dates.csv")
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
    # BoE at 12:00 London, and the one-off 12:02 on 8 May 2025 (BST).
    assert ("UK_BOE", datetime(2026, 12, 17, 12, 0)) in times
    assert ("UK_BOE", datetime(2025, 5, 8, 11, 2)) in times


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


def test_seed_files_are_consistent(seeds_dir):
    definitions = _rows(seeds_dir / "event_definitions.csv")
    codes = [d["code"] for d in definitions]
    assert len(codes) == len(set(codes))
    for d in definitions:
        ZoneInfo(d["release_tz"])  # raises if the zone name is wrong
        assert d["time_verified"] in {"true", "false"}

    # FOMC statements come out on Wednesdays, BoE decisions on Thursdays.
    for filename, weekday in (("fomc_dates.csv", 2), ("boe_mpc_dates.csv", 3)):
        days = [date.fromisoformat(r["date"]) for r in _rows(seeds_dir / filename)]
        assert days == sorted(days)
        assert len(days) == len(set(days))
        assert all(d.weekday() == weekday for d in days), filename
