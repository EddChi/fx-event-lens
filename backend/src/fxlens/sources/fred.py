"""FRED / ALFRED API client (St. Louis Fed).

Docs: https://fred.stlouisfed.org/docs/api/fred/
Release dates: fred/release/dates. Values as known on a given day ("vintage"):
fred/series/observations with realtime_start = realtime_end = that day.
"""

import time as time_module
from datetime import date
from decimal import Decimal

import requests

from fxlens.sources.http import retrying_session

SOURCE = "fred"
BASE_URL = "https://api.stlouisfed.org/fred"

# FRED allows about 120 requests a minute per key. Stay under it.
MIN_SECONDS_BETWEEN_REQUESTS = 0.6


def parse_release_dates(payload: dict) -> list[date]:
    return sorted(date.fromisoformat(d["date"]) for d in payload.get("release_dates", []))


def parse_observations(payload: dict) -> list[tuple[date, Decimal]]:
    """Observations sorted oldest first. FRED marks missing values with '.'; those are skipped."""
    rows = [
        (date.fromisoformat(o["date"]), Decimal(o["value"]))
        for o in payload.get("observations", [])
        if o["value"] != "."
    ]
    return sorted(rows)


class FredClient:
    def __init__(
        self,
        api_key: str,
        session: requests.Session | None = None,
        base_url: str = BASE_URL,
        min_interval: float | None = None,
    ):
        if not api_key:
            raise ValueError("FRED_API_KEY is empty")
        self.api_key = api_key
        self.session = session or retrying_session()
        self.base_url = base_url.rstrip("/")
        self.min_interval = MIN_SECONDS_BETWEEN_REQUESTS if min_interval is None else min_interval
        self._last_request = 0.0

    def get(self, endpoint: str, params: dict) -> dict:
        wait = self._last_request + self.min_interval - time_module.monotonic()
        if wait > 0:
            time_module.sleep(wait)
        resp = self.session.get(
            f"{self.base_url}/{endpoint}",
            params={**params, "api_key": self.api_key, "file_type": "json"},
            timeout=30,
        )
        self._last_request = time_module.monotonic()
        resp.raise_for_status()
        return resp.json()

    def release_dates(self, release_id: int, start: date, end: date) -> dict:
        return self.get(
            "release/dates",
            {
                "release_id": release_id,
                "realtime_start": start.isoformat(),
                "realtime_end": end.isoformat(),
                "sort_order": "asc",
            },
        )

    def vintage(self, series_id: str, as_of: date, observation_start: date) -> dict:
        """The series as it was published on `as_of` (first print, before later revisions)."""
        return self.get(
            "series/observations",
            {
                "series_id": series_id,
                "realtime_start": as_of.isoformat(),
                "realtime_end": as_of.isoformat(),
                "observation_start": observation_start.isoformat(),
            },
        )
