"""ONS (Office for National Statistics) API: UK release dates and figures. No key needed.

Docs: https://developer.ons.gov.uk/
- Release dates: GET /v1/search/releases with query, release-type (type-published or
  type-upcoming), fromDate, toDate and limit (at most 1000). Each release has a title such as
  "Consumer price inflation, UK: November 2026" and a release_date in UTC
  ("2026-12-16T07:00:00.000Z").
- Figures: GET /v1/data?uri=<time series uri>. Returns the same JSON as the website's
  time series pages: "months" rows with date ("2026 NOV"), value (a string), label and
  updateDate. The old website /data links are being retired in favour of this one.

The values are the latest published, so they include later revisions (spec section 21).
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import requests

from fxlens.sources.http import retrying_session

SOURCE = "ons"
BASE_URL = "https://api.beta.ons.gov.uk/v1"

LONDON = ZoneInfo("Europe/London")

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]  # fmt: skip

# ONS moved these figures from 09:30 to 07:00 on 25 March 2020, but its calendar still gives
# 09:30 for the first two of ours (CPI, then retail sales):
# https://cy.ons.gov.uk/news/statementsandletters/changestopublicationtimesformarketsensitivestatistics
REAL_TIMES = {date(2020, 3, 25): time(7, 0), date(2020, 3, 26): time(7, 0)}


@dataclass(frozen=True)
class OnsEvent:
    query: str  # words for the release calendar search
    # Titles before "<Month> <Year>". Matched ignoring case, spacing, a semicolon for the
    # comma and the colon or comma before the month, with or without a trailing "time
    # series" (published at the same time), because ONS titles vary: "UK Labour Market
    # January 2025", "UK Labour Market:  October 2025", "Retail Sales; Great Britain:
    # June 2025", "Retail Sales; Great Britain, June 2025 time series". In 2017 they were
    # worded another way and the month was often short: "UK labour market statistics: Sept 2017".
    titles: tuple[str, ...]
    series_uri: str
    unit: str
    lag_months: int  # the figure's month is the title's month minus this


# Checked against the ONS site on 18 Dec 2026 (spec section 21).
ONS_EVENTS: dict[str, OnsEvent] = {
    # D7G7: CPI annual rate, all items. Never revised.
    "UK_CPI": OnsEvent(
        query="consumer price inflation",
        titles=("Consumer price inflation, UK", "UK consumer price inflation"),
        series_uri="/economy/inflationandpriceindices/timeseries/d7g7/mm23",
        unit="% y/y",
        lag_months=0,
    ),
    # MGSX: unemployment rate, 16 and over, seasonally adjusted. A rolling three-month
    # figure, stored under its middle month: the December release covers August to
    # October, row "SEP". Some months' bulletins are missing from the search, but the
    # time series release on the same day is always there.
    "UK_LABOUR": OnsEvent(
        query="labour market",
        titles=(
            "UK Labour Market",
            "UK labour market statistics",
            "Labour market overview, UK",
            "Labour market statistics time series",
        ),
        series_uri="/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
        unit="%",
        lag_months=3,
    ),
    # ECYX: monthly GDP (GVA basis), growth on the previous month. Revised later.
    "UK_GDP": OnsEvent(
        query="GDP monthly estimate",
        titles=("GDP monthly estimate, UK",),
        series_uri="/economy/grossdomesticproductgdp/timeseries/ecyx/mgdp",
        unit="% m/m",
        lag_months=0,
    ),
    # J5EC: retail sales volume, all retailing including fuel, seasonally adjusted, growth
    # on the previous month. Revised later.
    "UK_RETAIL": OnsEvent(
        query="retail sales",
        titles=("Retail sales, Great Britain", "Retail sales in Great Britain"),
        series_uri="/businessindustryandtrade/retailindustry/timeseries/j5ec/drsi",
        unit="% m/m",
        lag_months=0,
    ),
}


@dataclass(frozen=True)
class Release:
    month: date  # first day of the month the figure is for
    at_utc: datetime


def add_months(d: date, n: int) -> date:
    index = d.year * 12 + d.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def _month_number(name: str) -> int | None:
    """1 for "January" or "Jan". None for a word that is not a month."""
    name = name.lower()
    matches = [i for i, m in enumerate(MONTH_NAMES, 1) if m.lower().startswith(name)]
    if len(matches) == 1 and len(name) >= 3:
        return matches[0]
    return None


def parse_releases(payload: dict, event: OnsEvent) -> list[Release]:
    """The event's bulletins, oldest first. Other releases that matched the search words
    (time series files, other statistics) are dropped by their title."""
    names = "|".join(re.escape(t) for t in event.titles)
    pattern = re.compile(rf"^(?:{names})[:,]? ([a-z]+) (\d{{4}})(?: time series)?$", re.IGNORECASE)
    found: dict[date, datetime] = {}
    for row in payload.get("releases", []):
        d = row.get("description", row)
        title = " ".join(str(d.get("title", "")).replace(";", ",").split())
        match = pattern.match(title)
        month = _month_number(match.group(1)) if match else None
        if match is None or month is None or d.get("cancelled"):
            continue
        titled = date(int(match.group(2)), month, 1)
        at = datetime.fromisoformat(str(d["release_date"]).replace("Z", "+00:00"))
        at = at.astimezone(LONDON)
        if real := REAL_TIMES.get(at.date()):
            at = datetime.combine(at.date(), real, LONDON)
        found[add_months(titled, -event.lag_months)] = at.astimezone(UTC)
    return [Release(month, at) for month, at in sorted(found.items())]


def parse_months(payload: dict) -> dict[date, str]:
    """Monthly values by month, as the strings ONS gives ("3.6"). Blank values are left out."""
    out = {}
    for row in payload.get("months", []):
        year, _, mon = str(row.get("date", "")).partition(" ")
        value = str(row.get("value", "")).strip()
        if mon in MONTHS and year.isdigit() and value:
            out[date(int(year), MONTHS.index(mon) + 1, 1)] = value
    return out


class OnsClient:
    def __init__(self, session: requests.Session | None = None, base_url: str = BASE_URL):
        self.session = session or retrying_session()
        self.base_url = base_url.rstrip("/")

    def get(self, path: str, params: dict) -> dict:
        resp = self.session.get(f"{self.base_url}/{path}", params=params, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def releases(self, query: str, since: date, until: date, upcoming: bool = False) -> dict:
        """One request a year: a search over all years finds more than the limit of 1000."""
        found = []
        for year in range(since.year, until.year + 1):
            payload = self.get(
                "search/releases",
                {
                    "query": query,
                    "release-type": "type-upcoming" if upcoming else "type-published",
                    "fromDate": max(since, date(year, 1, 1)).isoformat(),
                    "toDate": min(until, date(year, 12, 31)).isoformat(),
                    "sort": "release_date_asc",
                    "limit": 1000,
                },
            )
            found += payload.get("releases") or []  # null when nothing matches
        return {"releases": found}

    def series(self, uri: str) -> dict:
        return self.get("data", {"uri": uri})
