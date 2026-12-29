"""Pounds into USDC around a release, and back once it is up 0.5%. Pure functions, no I/O.

Eddy's trade (spec section 36): change pounds into dollars shortly before or after a
release, and change back as soon as that makes 0.5% more pounds. It gains when GBP/USD
falls. The 0.5% is reached often, so the win rate alone says little. What matters is what
the trades that never got there cost, and whether an ordinary day does just as well.

The questions, times and limits below were fixed on 29 Dec 2026, before any result was
seen. Changing them to get a nicer answer would find luck, not an edge.

Prices: M5 candles. Buying dollars gets the bid at the close of the last candle that
ended by the entry. The way back is a limit order, filled when the ask touches the target.
At a deadline it is sold at the ask of the first candle from then on.
"""

import random
from array import array
from bisect import bisect_left
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import mean, median
from zoneinfo import ZoneInfo

AMOUNT = 1000.0  # pounds put into each trade
TARGET = 0.005
OTHER_TARGETS = (0.0025, 0.01)  # shown for comparison only
FEE = 0.00001  # Coinbase taker fee on USDC-GBP, each way (Eddy's account)
HIGH_FEE = 0.0005  # each way: what if the real cost on Coinbase is much higher?
ENTRIES = {"before": -30, "after": 5}  # minutes from the release
DEADLINES = (1, 7, 28)  # days, moved to Monday when they fall on a weekend
NO_LIMIT = 0  # stands for "wait as long as it takes"
BIG_FIVE = ("US_CPI", "US_NFP", "US_FOMC", "UK_BOE", "UK_CPI")
JUMP = 0.001  # a first five minutes of 0.1% or more counts as a jump
AVERAGE_DAYS = 20  # weekdays in "its recent average"
CONTROL_DAYS = 14  # ordinary days are taken from this far each side of a release
CLEAR = timedelta(hours=3)  # with no tracked release this close to the same clock time
MIN_TRADES = 30
MAX_CHANCE = 0.01

BAR = 300  # seconds
STALE = 900
BLOCK = 256
DAY = 86400


class Bars:
    """M5 candles, oldest first, with the lowest and highest of each block for quick search."""

    def __init__(self, rows: Iterable[tuple[int, float, float, float, float]]):
        """rows: candle start in epoch seconds, bid close, ask open, ask low, ask close."""
        self.ts = array("q")
        self.bid_c, self.ask_o, self.ask_l, self.ask_c = (array("d") for _ in range(4))
        for ts, *prices in rows:
            if self.ts and ts <= self.ts[-1]:
                raise ValueError("candles must be in time order, each once")
            self.ts.append(ts)
            for column, p in zip(
                (self.bid_c, self.ask_o, self.ask_l, self.ask_c), prices, strict=True
            ):
                column.append(p)
        starts = range(0, len(self.ts), BLOCK)
        self._low = [min(self.ask_l[i : i + BLOCK]) for i in starts]
        self._high = [max(self.ask_c[i : i + BLOCK]) for i in starts]

    def __len__(self) -> int:
        return len(self.ts)

    def index_from(self, epoch: float) -> int:
        """The first candle that starts at or after this time."""
        return bisect_left(self.ts, epoch)

    def last_closed(self, epoch: float) -> int | None:
        """The candle whose close is the price at this time, or None if it is too old."""
        i = bisect_left(self.ts, epoch - BAR + 1) - 1
        return None if i < 0 or epoch - (self.ts[i] + BAR) >= STALE else i

    def mid(self, epoch: float) -> float | None:
        i = self.last_closed(epoch)
        return None if i is None else (self.bid_c[i] + self.ask_c[i]) / 2

    def first_at_or_below(self, price: float, start: int) -> int | None:
        i = start
        while i < len(self):
            if i % BLOCK == 0 and self._low[i // BLOCK] > price:
                i += BLOCK
                continue
            if self.ask_l[i] <= price:
                return i
            i += 1
        return None

    def highest(self, start: int, stop: int) -> float:
        """The highest ask close from start up to stop (not included)."""
        top, i = 0.0, start
        while i < stop:
            if i % BLOCK == 0 and i + BLOCK <= stop:
                top = max(top, self._high[i // BLOCK])
                i += BLOCK
            else:
                top = max(top, self.ask_c[i])
                i += 1
        return top


@dataclass(frozen=True)
class Outcome:
    net: float  # pounds made on AMOUNT, after the spread and fees
    hit: bool
    days: float  # until it was changed back, or until the data ends
    dip: float  # the furthest down it was on the way, in pounds (0 or less)


@dataclass(frozen=True)
class RoundTrip:
    start: int
    by_deadline: dict[int, Outcome]  # NO_LIMIT too; a deadline after the data ends is left out


def deadline_after(start: int, days: int) -> int:
    end = start + days * DAY
    weekday = datetime.fromtimestamp(end, UTC).weekday()
    return end + max(0, 7 - weekday) * DAY if weekday >= 5 else end


def round_trip(
    bars: Bars, start: int, target: float = TARGET, fee: float = FEE
) -> RoundTrip | None:
    """The trade opened at `start`, or None without a fresh price then."""
    entry = bars.last_closed(start)
    first = bars.index_from(start)
    if entry is None or first >= len(bars):
        return None
    dollars = AMOUNT * bars.bid_c[entry] * (1 - fee)

    def pounds(ask: float) -> float:
        return dollars * (1 - fee) / ask - AMOUNT

    hit = bars.first_at_or_below(dollars * (1 - fee) / (AMOUNT * (1 + target)), first)
    out = {}
    for days in (*DEADLINES, NO_LIMIT):
        stop = len(bars) if days == NO_LIMIT else bars.index_from(deadline_after(start, days))
        if days != NO_LIMIT and stop >= len(bars):
            continue
        done = hit is not None and hit < stop
        end = hit if done else stop
        dip = min(0.0, pounds(bars.highest(first, end))) if end > first else 0.0
        if done:
            net, closed = AMOUNT * target, bars.ts[hit]
        elif days == NO_LIMIT:
            net, closed = pounds(bars.ask_c[-1]), bars.ts[-1]
        else:
            net, closed = pounds(bars.ask_o[stop]), bars.ts[stop]
        out[days] = Outcome(net, done, (closed - start) / DAY, min(dip, net))
    return RoundTrip(start, out)


def ordinary_starts(release: datetime, tz: str, offset: int, releases: Sequence[int]) -> list[int]:
    """The same clock time on the weekdays around a release that have no tracked release
    near it. `releases` holds every tracked release in epoch seconds, sorted."""
    zone = ZoneInfo(tz)
    local = release.astimezone(zone)
    clear = CLEAR.total_seconds()
    out = []
    for d in range(-CONTROL_DAYS, CONTROL_DAYS + 1):
        day = local.date() + timedelta(days=d)
        if day.weekday() >= 5:
            continue
        at = int(datetime.combine(day, local.time(), tzinfo=zone).timestamp())
        i = bisect_left(releases, at - clear)
        if i < len(releases) and releases[i] <= at + clear:
            continue
        out.append(at + offset * 60)
    return out


@dataclass(frozen=True)
class Case:
    """One trade, with the average of the same trade on the ordinary days around it."""

    start: int
    outcome: Outcome
    usual_net: float | None
    usual_hit: float | None


@dataclass(frozen=True)
class Result:
    trades: int
    hits: int
    net: float  # average pounds a trade
    typical_loss: float | None  # median of the trades that did not reach the target
    worst: float
    worst_dip: float
    chance: float | None  # how easily luck alone gives an average this far from zero
    usual_hit: float | None  # share of ordinary days that reached the target
    extra: float | None  # average pounds more than on ordinary days
    extra_chance: float | None
    older: float | None  # `net` in the older and the newer half
    newer: float | None
    verdict: str


def quarter(epoch: int) -> tuple[int, int]:
    d = datetime.fromtimestamp(epoch, UTC)
    return d.year, (d.month - 1) // 3


def chance_of_luck(values: Sequence[tuple[int, float]], draws: int = 4000) -> float | None:
    """Two-sided bootstrap of the average against zero. Whole quarters are drawn, since
    trades close together ride the same move of the pound and are not separate evidence."""
    blocks: dict[tuple[int, int], list[float]] = {}
    for start, v in values:
        blocks.setdefault(quarter(start), []).append(v)
    if len(blocks) < 8:
        return None
    sums = [(sum(b), len(b)) for b in blocks.values()]
    centre = mean(v for _, v in values)
    rng = random.Random(2026)
    beyond = 0
    for _ in range(draws):
        drawn = rng.choices(sums, k=len(sums))
        if abs(sum(s for s, _ in drawn) / sum(n for _, n in drawn) - centre) >= abs(centre):
            beyond += 1
    return (beyond + 1) / (draws + 1)


def assess(cases: Sequence[Case], days: int) -> Result | None:
    """Holds up: enough trades, unlikely to be luck, money made in both halves, and more
    than on ordinary days, itself unlikely to be luck.

    Waiting without a limit gets no verdict. Nearly every trade then ends at the target,
    also when prices are pure chance, and the few that never do hold all of the loss."""
    if not cases:
        return None
    cases = sorted(cases, key=lambda c: c.start)
    nets = [c.outcome.net for c in cases]
    losses = [c.outcome.net for c in cases if not c.outcome.hit]
    paired = [c for c in cases if c.usual_net is not None]
    half = len(cases) // 2
    older, newer = (mean(nets[:half]), mean(nets[half:])) if half else (None, None)
    chance = chance_of_luck([(c.start, c.outcome.net) for c in cases])
    extras = [(c.start, c.outcome.net - c.usual_net) for c in paired]
    extra = mean(v for _, v in extras) if extras else None
    extra_chance = chance_of_luck(extras) if extras else None

    def sure(p: float | None) -> bool:
        return p is not None and p < MAX_CHANCE

    if days == NO_LIMIT:
        verdict = "not judged"
    elif len(cases) < MIN_TRADES:
        verdict = "too few"
    elif sure(chance) and max(older, newer) < 0:
        verdict = "loses"
    elif sure(chance) and min(older, newer) > 0 and (extra is None or extra > 0):
        verdict = "holds up" if extra is None or sure(extra_chance) else "no better than usual"
    else:
        verdict = "could be luck"
    return Result(
        trades=len(cases),
        hits=sum(c.outcome.hit for c in cases),
        net=mean(nets),
        typical_loss=median(losses) if losses else None,
        worst=min(nets),
        worst_dip=min(c.outcome.dip for c in cases),
        chance=chance,
        usual_hit=mean(c.usual_hit for c in paired) if paired else None,
        extra=extra,
        extra_chance=extra_chance,
        older=older,
        newer=newer,
        verdict=verdict,
    )


@dataclass(frozen=True)
class Pot:
    end: float  # what AMOUNT became, taking every trade it was free for
    trades: int
    lowest: float  # the least it was worth at any time


def one_pot(cases: Sequence[Case]) -> Pot:
    """One pot of money, so a trade is missed while the last one is still open."""
    value = lowest = AMOUNT
    free_from, taken = 0.0, 0
    for c in sorted(cases, key=lambda c: c.start):
        if c.start < free_from:
            continue
        lowest = min(lowest, value * (1 + c.outcome.dip / AMOUNT))
        value *= 1 + c.outcome.net / AMOUNT
        free_from = c.start + c.outcome.days * DAY
        taken += 1
    return Pot(value, taken, lowest)


def first_move(bars: Bars, release: int) -> float | None:
    """GBP/USD over the five minutes after a release, as a fraction."""
    a, b = bars.mid(release), bars.mid(release + 300)
    return None if a is None or b is None else b / a - 1


def above_average(bars: Bars, start: int) -> bool | None:
    """Is the pound above its average at this time of day over the last 20 weekdays?"""
    now = bars.mid(start)
    past, day = [], start
    for _ in range(AVERAGE_DAYS):
        day -= DAY
        while datetime.fromtimestamp(day, UTC).weekday() >= 5:
            day -= DAY
        if (m := bars.mid(day)) is not None:
            past.append(m)
    return None if now is None or len(past) < AVERAGE_DAYS * 0.75 else now > mean(past)


@dataclass(frozen=True)
class Pick:
    name: str
    days: int
    older: Result
    newer: Result | None


def pick_then_check(options: dict[str, tuple[int, Sequence[Case]]], split: int) -> Pick | None:
    """The option that made the most per trade before `split`, and what it did after.
    Each option is its deadline in days and its trades."""
    best = None
    for name, (days, cases) in options.items():
        # Closed before the split, so that no trade is counted on both sides of it.
        old = [c for c in cases if c.start + c.outcome.days * DAY < split]
        if len(old) < MIN_TRADES:
            continue
        r = assess(old, days)
        if best is None or r.net > best.older.net:
            best = Pick(name, days, r, assess([c for c in cases if c.start >= split], days))
    return best


def make_cases(
    releases: Iterable[tuple[int, Sequence[int]]],
    trade: Callable[[int], RoundTrip | None],
    days: int,
) -> list[Case]:
    """`releases`: the start of each trade and the starts of its ordinary days."""
    out = []
    for start, usual in releases:
        t = trade(start)
        if t is None or days not in t.by_deadline:
            continue
        same = [u.by_deadline[days] for s in usual if (u := trade(s)) and days in u.by_deadline]
        out.append(
            Case(
                start,
                t.by_deadline[days],
                mean(o.net for o in same) if same else None,
                mean(o.hit for o in same) if same else None,
            )
        )
    return out
