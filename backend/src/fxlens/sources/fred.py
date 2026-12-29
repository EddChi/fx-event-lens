"""FRED / ALFRED API client (St. Louis Fed).

Docs: https://fred.stlouisfed.org/docs/api/fred/
Release dates: fred/release/dates. Values as known on given days ("vintages"):
fred/series/observations with a real-time period. Each returned row carries its own
realtime_start and realtime_end, the days on which that value was the published one,
so one request covers both the release day and the day before it.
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


def parse_observations(payload: dict, as_of: date | None = None) -> list[tuple[date, Decimal]]:
    """Observations as published on `as_of`, or every row when `as_of` is None.

    Rows whose real-time period does not include `as_of` belong to another vintage.
    """
    """Observations sorted oldest first. FRED marks missing values with '.'; those are skipped."""
    rows = [
        (date.fromisoformat(o["date"]), Decimal(o["value"]))
        for o in payload.get("observations", [])
        if o["value"] != "." and (as_of is None or _published_on(o, as_of))
    ]
    return sorted(rows)


def _published_on(row: dict, as_of: date) -> bool:
    # FRED writes an open-ended period as 9999-12-31, which fromisoformat accepts.
    start = date.fromisoformat(row["realtime_start"])
    end = date.fromisoformat(row["realtime_end"])
    return start <= as_of <= end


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
        try:
            resp = self.session.get(
                f"{self.base_url}/{endpoint}",
                params={**params, "api_key": self.api_key, "file_type": "json"},
                timeout=30,
            )
            self._last_request = time_module.monotonic()
            resp.raise_for_status()
        except requests.RequestException as err:
            # The message holds the whole address, key included. "from None" keeps the
            # original out of the traceback as well.
            raise type(err)(str(err).replace(self.api_key, "[key]")) from None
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

    def scheduled_dates(self, release_id: int, start: date) -> dict:
        """Release dates from `start` on, including future ones, which have no data yet."""
        return self.get(
            "release/dates",
            {
                "release_id": release_id,
                "realtime_start": start.isoformat(),
                "realtime_end": "9999-12-31",
                "include_release_dates_with_no_data": "true",
                "sort_order": "asc",
            },
        )

    def vintages(self, series_id: str, start: date, end: date, observation_start: date) -> dict:
        """Every value of the series published on any day from `start` to `end`.

        Use parse_observations(payload, as_of=day) to pick out one day's vintage.
        """
        return self.get(
            "series/observations",
            {
                "series_id": series_id,
                "realtime_start": start.isoformat(),
                "realtime_end": end.isoformat(),
                "observation_start": observation_start.isoformat(),
            },
        )
