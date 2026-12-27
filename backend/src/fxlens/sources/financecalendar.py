"""Finance Calendar API client: past forecasts (consensus) of US releases. Paid plan.

Reference: https://www.financecalendar.com/api/reference/ (GET /history/consensus, read on
27 Dec 2026). Private use and storage are allowed; never commit or publish the data.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import requests

from fxlens.sources.http import retrying_session

SOURCE = "financecalendar"
BASE_URL = "https://www.financecalendar.com/wp-json/fc/v1"
PAGE_SIZE = 500  # the most the API allows


class FinanceCalendarError(RuntimeError):
    """The API refused the request. The message is its own explanation, without the key."""


@dataclass(frozen=True)
class Series:
    code: str  # Finance Calendar's series code
    unit: str  # a word its unit must contain
    divide_by: int = 1  # turns its figure into the unit we store
    stage: str | None = None  # keep only this stage, for GDP's three estimates


# The series whose figure is the same as the actual we store for the event. The Fed's rate
# is left out: we store no actual for it, so it has no surprise.
CONSENSUS_SERIES: dict[str, Series] = {
    "US_NFP": Series("us-nfp", "job", divide_by=1000),  # we store thousands of jobs
    "US_CPI": Series("us-cpi-mom", "% m/m"),
    "US_PCE": Series("us-core-pce-mom", "% m/m"),
    "US_GDP": Series("us-gdp-qoq-annualised", "% q/q", stage="advance"),
    "US_RETAIL": Series("us-retail-sales", "% m/m"),
}


@dataclass(frozen=True)
class PastForecast:
    release_at_utc: datetime
    consensus: Decimal
    actual: Decimal | None


def parse_page(payload: dict, series: Series) -> list[PastForecast]:
    """The rows with a consensus, in our unit. Raises ValueError for an unexpected unit,
    because a figure in the wrong unit would look like a huge surprise."""
    rows = []
    for r in payload["rows"]:
        unit = r["unit"].lower()
        if series.unit not in unit or "thousand" in unit:
            raise ValueError(f"{series.code} came in {r['unit']!r}, expected {series.unit!r}.")
        if r.get("consensus") is None or (series.stage and r.get("stage") != series.stage):
            continue
        actual = r.get("actual")
        rows.append(
            PastForecast(
                datetime.fromisoformat(r["release_at_utc"]),
                Decimal(r["consensus"]) / series.divide_by,
                None if actual is None else Decimal(actual) / series.divide_by,
            )
        )
    return rows


class FinanceCalendarClient:
    def __init__(
        self, api_key: str, session: requests.Session | None = None, base_url: str = BASE_URL
    ):
        if not api_key:
            raise ValueError("FINANCE_CALENDAR_API_KEY is empty")
        self.session = session or retrying_session()
        self.session.headers["X-API-Key"] = api_key
        self.base_url = base_url.rstrip("/")

    def consensus_pages(self, series_code: str) -> Iterator[dict]:
        """Every release the plan allows, oldest first, one page at a time."""
        params: dict[str, str | int] = {"series": series_code, "limit": PAGE_SIZE}
        while True:
            resp = self.session.get(f"{self.base_url}/history/consensus", params=params, timeout=30)
            if not resp.ok:
                raise FinanceCalendarError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            page = resp.json()
            yield page
            cursor = page.get("next_cursor")
            if not page["has_more"] or not cursor or cursor == params.get("cursor"):
                return
            params["cursor"] = cursor
