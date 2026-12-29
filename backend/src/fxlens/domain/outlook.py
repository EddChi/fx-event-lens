"""The "Outlook" page: the one indicator that held up in the study of section 37, and a live
record of it. Pure functions and the study's fixed results.

Every Wednesday US and UK inflation and unemployment say which central bank should have the
higher interest rate, and so whether to lean towards dollars or pounds. The rule is the
study's "economy" and must stay as it is: changing it would make the hit rates below untrue.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fxlens.domain.indicators import policy_pull

LONDON = ZoneInfo("Europe/London")
RATE_SET_AT = time(16, 0)  # the Bank of England's GBP/USD rate is the market's at 4pm
CHECKS = (4, 13)  # weeks after a call at which it is judged
US_LAG, UK_LAG = 2, 3  # months until a month's figures count as known, as in the study


@dataclass(frozen=True)
class HitRate:
    weeks: int
    right: float
    usual: float  # the same for the indicator slid along the years, so by luck
    chance: float  # that luck alone does as well


# Held-back years, 2017 to 24 Dec 2026, from `fxlens study indicators` on 29 Dec 2026.
STUDY = (HitRate(4, 0.55, 0.50, 0.030), HitRate(13, 0.60, 0.50, 0.035))


@dataclass(frozen=True)
class Past:
    start: date
    view: str
    dollar: float | None  # what the dollar gained against the pound until the next call


# Every call behind those hit rates, worked out afterwards with today's figures.
HISTORY = (
    Past(date(2015, 5, 6), "dollars", 0.177),
    Past(date(2017, 6, 7), "pounds", -0.035),
    Past(date(2018, 6, 6), "dollars", 0.022),
    Past(date(2018, 11, 7), "pounds", 0.031),
    Past(date(2018, 12, 5), "dollars", 0.010),
    Past(date(2019, 1, 2), "pounds", -0.010),
    Past(date(2019, 6, 5), "dollars", 0.013),
    Past(date(2019, 7, 3), "pounds", -0.024),
    Past(date(2019, 11, 6), "dollars", 0.041),
    Past(date(2020, 5, 6), "pounds", -0.094),
    Past(date(2021, 2, 3), "dollars", 0.190),
    Past(date(2022, 9, 7), "pounds", -0.082),
    Past(date(2024, 5, 1), "dollars", -0.081),
    Past(date(2025, 7, 2), "pounds", -0.001),
    Past(date(2026, 5, 6), "dollars", None),
)


@dataclass(frozen=True)
class Side:
    """One country's newest month whose figures count as known."""

    month: date
    inflation: float
    jobless: float
    pull: float  # 1.5 x inflation, minus unemployment above its 5 year average


def side(
    inflation: Mapping[date, float], jobless: Mapping[date, float], day: date, lag: int
) -> Side | None:
    """None when the newest usable month is over half a year old."""
    pulls = policy_pull(inflation, jobless)
    newest = day.year * 12 + day.month - 1 - lag
    months = [m for m in pulls if 0 <= newest - (m.year * 12 + m.month - 1) <= 6]
    if not months:
        return None
    m = max(months)
    return Side(m, inflation[m], jobless[m], pulls[m])


def view(us: Side, uk: Side) -> str:
    return "dollars" if us.pull > uk.pull else "pounds" if us.pull < uk.pull else "neither"


def call_week(now: datetime) -> date:
    """The Wednesday this moment belongs to: today or the last one, in the UK."""
    today = now.astimezone(LONDON).date()
    return today - timedelta(days=(today.weekday() - 2) % 7)


def priced_from(decided: datetime) -> date:
    """The first day whose 4pm rate was still unknown when the call was made."""
    local = decided.astimezone(LONDON)
    return local.date() + timedelta(days=local.time() >= RATE_SET_AT)


def right(call: str, start: float | None, end: float | None) -> bool | None:
    """Whether the dollar then went the way the call said. None: not known, or no call."""
    if start is None or end is None or start == end or call not in ("dollars", "pounds"):
        return None
    return (start > end) == (call == "dollars")
