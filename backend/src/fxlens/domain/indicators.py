"""Do slow indicators say whether the pound or the dollar does better next? Pure functions.

Spec section 37. Every Wednesday each indicator says "dollars", "pounds" or nothing, from
figures already published that day. The test is what the dollar then did over 1, 4 and 13
weeks. All results are in pounds: dollars gain when GBP/USD falls.

The indicators, periods and limits below were fixed on 29 Dec 2026, before any result was
seen. Changing them to get a nicer answer would find luck, not an edge.
"""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from operator import mul
from statistics import mean

OLDER_FROM = date(1993, 1, 1)  # after the pound left the ERM in September 1992
HELD_BACK_FROM = date(2017, 1, 1)
HORIZONS = (1, 4, 13)  # weeks
MAX_CHANCE = 0.05  # in the older years, and again in the held-back years
COST = 0.0005  # each way: far above Coinbase's 0.001%, to leave room for the spread
GAP = 26  # weeks: a shifted copy starts at least this far from the real one

YEAR, QUARTER, FUNDS_WEEKS, FUNDS_AVERAGE = 52, 13, 4, 156
NAMES = {
    "rate_gap": "Rate gap: the US pays more than the UK",
    "rate_move": "Rate gap moved towards the US in 3 months",
    "economy": "US inflation and jobs call for higher rates",
    "trend_year": "The dollar rose over the past year",
    "trend_quarter": "The dollar rose over the past 3 months",
    "funds": "Funds hold fewer pounds than usual",
    "funds_move": "Funds sold pounds over 4 weeks",
    "votes": "Majority of rate gap, economy, year, funds",
}
VOTERS = ("rate_gap", "economy", "trend_year", "funds")


class Dated:
    """Values by the day they became known."""

    def __init__(self, values: Mapping[date, float]):
        self.days = sorted(values)
        self.values = [values[d] for d in self.days]

    def on(self, day: date, stale: int) -> float | None:
        """The newest value known by `day`, or None when it is over `stale` days old."""
        i = bisect_right(self.days, day) - 1
        return None if i < 0 or (day - self.days[i]).days > stale else self.values[i]

    def from_(self, day: date, within: int) -> float | None:
        """The first value on or after `day`, at most `within` days later."""
        i = bisect_right(self.days, day - timedelta(days=1))
        if i == len(self.days) or (self.days[i] - day).days > within:
            return None
        return self.values[i]


@dataclass(frozen=True)
class Figures:
    """Each series by the day it became known. `policy` is the pull on the central bank's
    rate, 1.5 x inflation minus how far unemployment is above its 5 year average (the
    Taylor rule, with Okun's law for the output gap). `funds` is net pounds held as a
    share of all open contracts."""

    price: Dated
    us_rate: Dated
    uk_rate: Dated
    us_policy: Dated
    uk_policy: Dated
    funds: Dated


def policy_pull(inflation: Mapping[date, float], jobless: Mapping[date, float]) -> dict:
    """By month. The 5 year average uses that month and the 59 before it."""
    months = sorted(jobless)
    out = {}
    for i, m in enumerate(months):
        if i >= 59 and m in inflation:
            usual = mean(jobless[x] for x in months[i - 59 : i + 1])
            out[m] = 1.5 * inflation[m] - (jobless[m] - usual)
    return out


def wednesdays(first: date, last: date) -> list[date]:
    day = first + timedelta(days=(2 - first.weekday()) % 7)
    return [day + timedelta(weeks=i) for i in range((last - day).days // 7 + 1)]


def sign(v: float | None) -> int:
    return 0 if v is None else (v > 0) - (v < 0)


def minus(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else a - b


def views(f: Figures, weeks: Sequence[date]) -> dict[str, list[int]]:
    """Per indicator and week: 1 for dollars, -1 for pounds, 0 for no view."""

    def rate_gap(day: date) -> float | None:
        before = day - timedelta(days=1)
        return minus(f.us_rate.on(before, 10), f.uk_rate.on(before, 10))

    def back(day: date, n: int) -> date:
        return day - timedelta(weeks=n)

    out: dict[str, list[int]] = {name: [] for name in NAMES}
    for w in weeks:
        gap, price, funds = rate_gap(w), f.price.on(w - timedelta(days=1), 10), f.funds.on(w, 100)
        past = [f.funds.on(back(w, n), 100) for n in range(FUNDS_AVERAGE)]
        usual = None if None in past else mean(past)
        before = w - timedelta(days=1)
        now = {
            "rate_gap": sign(gap),
            "rate_move": sign(minus(gap, rate_gap(back(w, QUARTER)))),
            "economy": sign(minus(f.us_policy.on(w, 100), f.uk_policy.on(w, 100))),
            "trend_year": sign(minus(f.price.on(back(before, YEAR), 10), price)),
            "trend_quarter": sign(minus(f.price.on(back(before, QUARTER), 10), price)),
            "funds": sign(minus(usual, funds)),
            "funds_move": sign(minus(f.funds.on(back(w, FUNDS_WEEKS), 100), funds)),
        }
        now["votes"] = sign(sum(now[v] for v in VOTERS))
        for name, view in now.items():
            out[name].append(view)
    return out


def dollar_gains(price: Dated, weeks: Sequence[date], horizon: int) -> list[float | None]:
    """What pounds put into dollars made, as a fraction, before costs."""
    out = []
    for w in weeks:
        start, end = price.from_(w, 6), price.from_(w + timedelta(weeks=horizon), 6)
        out.append(None if start is None or end is None else start / end - 1)
    return out


@dataclass(frozen=True)
class Result:
    weeks: int  # with a view
    dollars: float | None  # share of those weeks that said dollars
    right: float | None  # share where the dollar then went the way it said
    usual: float | None  # the same for the shifted copies
    edge: float | None  # dollar's gain after "dollars" minus its gain after "pounds"
    chance: float | None  # share of shifted copies that did as well or better


def _edge(view: Sequence[int], gains: Sequence[float], up: int, down: int) -> float:
    both = sum(map(mul, view, gains))
    size = sum(map(mul, map(abs, view), gains))
    return (size + both) / 2 / up - (size - both) / 2 / down


def assess(view: Sequence[int], gains: Sequence[float]) -> Result:
    """Luck: slide the indicator along the years, so that it no longer lines up with the
    prices but keeps its own long runs, and count how often that does as well."""
    n, up, down = len(view), view.count(1), view.count(-1)
    if not up or not down or n <= 2 * GAP:
        return Result(up + down, None, None, None, None, None)
    ways = [sign(g) for g in gains]
    edge = _edge(view, gains, up, down)
    twice, beaten, rights = [*view, *view], 0, []
    for shift in range(GAP, n - GAP + 1):
        moved = twice[shift : shift + n]
        beaten += _edge(moved, gains, up, down) >= edge
        rights.append(sum(map(mul, moved, ways)))
    made = up + down
    return Result(
        weeks=made,
        dollars=up / made,
        right=(1 + sum(map(mul, view, ways)) / made) / 2,
        usual=(1 + mean(rights) / made) / 2,
        edge=edge,
        chance=(beaten + 1) / (len(rights) + 1),
    )


def pot(view: Sequence[int], weekly: Sequence[float], horizon: int, cost: float = COST) -> float:
    """Yearly growth of a pot that is in dollars on "dollars" and in pounds otherwise,
    looked at every `horizon` weeks. The average over the possible first weeks."""
    ends = []
    for first in range(horizon):
        value, inside = 1.0, False
        for i in range(first, len(view)):
            if (i - first) % horizon == 0 and (view[i] == 1) != inside:
                value *= 1 - cost
                inside = not inside
            if inside:
                value *= 1 + weekly[i]
        ends.append(value ** (52 / (len(view) - first)) - 1)
    return mean(ends)


def better_than_no_change(
    older: tuple[Sequence[int], Sequence[float]], newer: tuple[Sequence[int], Sequence[float]]
) -> float:
    """How much smaller the squared error is than when guessing "no change". The forecast for
    each view is the average gain that followed it in the older years. Below 0 is worse."""
    forecast = {
        v: mean([g for w, g in zip(*older, strict=True) if w == v] or [0.0]) for v in (-1, 0, 1)
    }
    missed = sum((g - forecast[v]) ** 2 for v, g in zip(*newer, strict=True))
    return 1 - missed / sum(g * g for g in newer[1])


@dataclass(frozen=True)
class Verdict:
    name: str
    horizon: int
    older: Result
    newer: Result
    forecast: float
    older_pot: float
    newer_pot: float

    @property
    def passed_older(self) -> bool:
        r = self.older
        return r.chance is not None and r.chance < MAX_CHANCE and self.older_pot > 0

    @property
    def holds_up(self) -> bool:
        r = self.newer
        again = r.chance is not None and r.chance < MAX_CHANCE and self.newer_pot > 0
        return self.passed_older and again and self.forecast > 0


def study(f: Figures, last: date) -> list[Verdict]:
    """Every indicator over every horizon, in the older and in the held-back years."""
    weeks = wednesdays(OLDER_FROM, last)
    said = views(f, weeks)
    weekly = dollar_gains(f.price, weeks, 1)
    out = []
    for horizon in HORIZONS:
        gains = dollar_gains(f.price, weeks, horizon)
        # Finished before the split, so that no price is used on both sides of it.
        sides = (
            [
                i
                for i, w in enumerate(weeks)
                if w + timedelta(weeks=horizon, days=6) < HELD_BACK_FROM
            ],
            [i for i, w in enumerate(weeks) if w >= HELD_BACK_FROM and gains[i] is not None],
        )
        for name, view in said.items():
            parts = [([view[i] for i in s], [gains[i] for i in s]) for s in sides]
            pots = [
                pot(v, [weekly[i] for i in s], horizon)
                for (v, _), s in zip(parts, sides, strict=True)
            ]
            results = [assess(*p) for p in parts]
            out.append(Verdict(name, horizon, *results, better_than_no_change(*parts), *pots))
    return out
