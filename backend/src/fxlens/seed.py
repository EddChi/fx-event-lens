"""Load the hand-written CSVs in seeds/ into the database (`fxlens seed`)."""

import csv
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

from sqlalchemy import Engine, delete, func, select

from fxlens.db.models import EventDefinition, EventOccurrence
from fxlens.db.session import upsert
from fxlens.domain.timeutil import local_to_utc

# Seed files that list the dates of events no free API covers, keyed by event code.
DATE_FILES = {
    "US_FOMC": "fomc_dates.csv",
    "US_FOMC_MIN": "fomc_minutes_dates.csv",
    "UK_BOE": "boe_mpc_dates.csv",
    "US_ISM_MFG": "ism_manufacturing_dates.csv",
    "US_ISM_SVC": "ism_services_dates.csv",
}


@dataclass(frozen=True)
class SeedResult:
    event_definitions: int
    event_occurrences: int


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _parse_bool(value: str) -> bool:
    if value.strip().lower() not in {"true", "false"}:
        raise ValueError(f"Expected true or false, got {value!r}")
    return value.strip().lower() == "true"


def read_event_definitions(seeds_dir: Path) -> list[dict]:
    rows = []
    for r in _read_csv(seeds_dir / "event_definitions.csv"):
        rows.append(
            {
                "code": r["code"],
                "name": r["name"],
                "currency": r["currency"],
                "impact": r["impact"],
                "release_time_local": time.fromisoformat(r["release_time_local"]),
                "release_tz": r["release_tz"],
                "time_verified": _parse_bool(r["time_verified"]),
                "time_source": r["time_source"] or None,
                "fred_release_id": int(r["fred_release_id"]) if r["fred_release_id"] else None,
                "fred_series_id": r["fred_series_id"] or None,
                "value_transform": r["value_transform"] or None,
            }
        )
    return rows


def read_decision_dates(
    seeds_dir: Path, event_code: str, definition: dict, fetched_at: datetime
) -> list[dict]:
    """Turn a date file into occurrences, converting each local release time to UTC."""
    filename = DATE_FILES[event_code]
    rows = []
    for r in _read_csv(seeds_dir / filename):
        local_time = (
            time.fromisoformat(r["time_local"])
            if r["time_local"]
            else definition["release_time_local"]
        )
        rows.append(
            {
                "event_code": event_code,
                "release_at_utc": local_to_utc(
                    date.fromisoformat(r["date"]), local_time, definition["release_tz"]
                ),
                "source": f"seed:{filename}",
                "fetched_at": fetched_at,
            }
        )
    return rows


def run_seed(engine: Engine, seeds_dir: Path) -> SeedResult:
    """Upsert event definitions and the dates kept by hand. Safe to re-run. A future date that is
    no longer in its file (moved or cancelled) is removed; past releases are never touched."""
    definitions = read_event_definitions(seeds_dir)
    by_code = {d["code"]: d for d in definitions}
    now = datetime.now(UTC)
    by_event = {
        code: read_decision_dates(seeds_dir, code, by_code[code], now) for code in DATE_FILES
    }
    occurrences = [row for rows in by_event.values() for row in rows]

    with engine.begin() as conn:
        upsert(
            conn,
            EventDefinition.__table__,
            definitions,
            key=["code"],
            update=[c for c in definitions[0] if c != "code"],
        )
        upsert(
            conn,
            EventOccurrence.__table__,
            occurrences,
            key=["event_code", "release_at_utc"],
        )
        for code, rows in by_event.items():
            conn.execute(
                delete(EventOccurrence).where(
                    EventOccurrence.event_code == code,
                    EventOccurrence.source == f"seed:{DATE_FILES[code]}",
                    EventOccurrence.release_at_utc > now,
                    EventOccurrence.release_at_utc.not_in([r["release_at_utc"] for r in rows]),
                )
            )
        n_defs = conn.scalar(select(func.count()).select_from(EventDefinition))
        n_occ = conn.scalar(select(func.count()).select_from(EventOccurrence))
    return SeedResult(event_definitions=n_defs or 0, event_occurrences=n_occ or 0)
