"""`fxlens ingest round-trip` and `fxlens study round-trip`: collect the prices and dates for
domain/round_trip.py, and print the answer (spec section 36).

Everything stays in data/round-trip/, apart from the app's database: one CSV of M5 candles
a month, and a small SQLite file with the release dates. A finished month is not fetched
again, so a stopped run can simply be started again."""

import csv
import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select

from fxlens.db.models import Base, EventDefinition, EventOccurrence
from fxlens.db.session import make_engine
from fxlens.domain import round_trip as rt
from fxlens.ingest_history import SKIP_WHEN_SHARED, ingest_history
from fxlens.ingest_ons import ingest_ons
from fxlens.seed import run_seed
from fxlens.sources.fred import FredClient
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_oanda_time
from fxlens.sources.ons import ONS_EVENTS, OnsClient

PAIR = "GBP_USD"
SINCE = date(2017, 1, 1)
# ADP changed its method in August 2022, and FRED's series starts there.
LATER_START = {"US_ADP": date(2022, 10, 1)}
PRICES_FROM = date(2016, 12, 1)  # a month earlier, for the 20 day average
SPLIT = datetime(2023, 1, 1, tzinfo=UTC)  # choose on 2017 to 2022, check on 2023 onwards
WORKERS = 4  # as in update.py, inside OANDA's limits
COLUMNS = ("time", "bid_close", "ask_open", "ask_low", "ask_close")


def folder(root: Path) -> Path:
    return root / "data" / "round-trip"


def open_dates(where: Path) -> Engine:
    where.mkdir(parents=True, exist_ok=True)
    engine = make_engine(f"sqlite:///{where / 'dates.db'}")
    Base.metadata.create_all(engine)
    return engine


def collect_dates(
    where: Path, seeds: Path, fred: FredClient, ons: OnsClient, today: date
) -> dict[str, int]:
    """Every tracked release since 2017, from the seeds, FRED and the ONS."""
    engine = open_dates(where)
    run_seed(engine, seeds)
    with engine.connect() as conn:
        codes = conn.scalars(
            select(EventDefinition.code).where(EventDefinition.fred_series_id.is_not(None))
        ).all()
    for code in sorted(codes, key=lambda c: (c in SKIP_WHEN_SHARED, c)):
        since = LATER_START.get(code, SINCE)
        ingest_history(engine, fred, code, since, today, where / "raw", seeds)
    for code in ONS_EVENTS:
        ingest_ons(engine, ons, code, SINCE, today, where / "raw")
    counts: dict[str, int] = {}
    for r in load_releases(engine, datetime.now(UTC)):
        counts[r.code] = counts.get(r.code, 0) + 1
    return counts


def months(first: date, now: datetime) -> Iterator[tuple[datetime, datetime]]:
    start = datetime(first.year, first.month, 1, tzinfo=UTC)
    while start < now:
        end = (start + timedelta(days=32)).replace(day=1)
        yield start, end
        start = end


def month_file(where: Path, start: datetime) -> Path:
    return where / "prices" / f"{PAIR}_M5_{start:%Y-%m}.csv"


def collect_prices(
    where: Path, client: OandaClient, now: datetime, say: Callable[[str], None]
) -> int:
    """Fetch the months not stored yet. The current month is always fetched again."""
    todo = [
        (s, e) for s, e in months(PRICES_FROM, now) if e > now or not month_file(where, s).exists()
    ]
    (where / "prices").mkdir(parents=True, exist_ok=True)

    def fetch(start: datetime, end: datetime) -> None:
        rows = []
        for _, payload in client.fetch_range(CandleRequest(PAIR, "M5", start, min(end, now))):
            for c in payload.get("candles", []):
                if c["complete"]:
                    ts = int(parse_oanda_time(c["time"]).timestamp())
                    rows.append((ts, c["bid"]["c"], c["ask"]["o"], c["ask"]["l"], c["ask"]["c"]))
        path = month_file(where, start)
        part = path.with_suffix(".part")
        with part.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([COLUMNS, *rows])
        os.replace(part, path)  # so a stopped run never leaves half a month behind

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        jobs = [pool.submit(fetch, s, e) for s, e in todo]
        for done, job in enumerate(as_completed(jobs), 1):
            job.result()
            if done % 12 == 0 or done == len(jobs):
                say(f"  prices: {done} of {len(jobs)} months")
    return len(todo)


def load_bars(where: Path) -> rt.Bars:
    def rows():
        for path in sorted((where / "prices").glob(f"{PAIR}_M5_*.csv")):
            with path.open(newline="", encoding="utf-8") as f:
                reader = csv.reader(f)
                next(reader)
                for ts, *prices in reader:
                    yield (int(ts), *map(float, prices))

    return rt.Bars(rows())


@dataclass(frozen=True)
class Release:
    code: str
    at: datetime
    tz: str


def load_releases(engine: Engine, now: datetime) -> list[Release]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                EventOccurrence.event_code,
                EventOccurrence.release_at_utc,
                EventDefinition.release_tz,
            )
            .join(EventDefinition, EventDefinition.code == EventOccurrence.event_code)
            .order_by(EventOccurrence.release_at_utc, EventOccurrence.event_code)
        ).all()
    start = datetime(SINCE.year, SINCE.month, SINCE.day, tzinfo=UTC)
    out = [Release(c, t if t.tzinfo else t.replace(tzinfo=UTC), tz) for c, t, tz in rows]
    return [r for r in out if start <= r.at < now]


def label(days: int) -> str:
    return {rt.NO_LIMIT: "no limit", 1: "1 day", 7: "1 week", 28: "4 weeks"}[days]


def report(bars: rt.Bars, releases: list[Release]) -> Iterator[str]:
    """The answer as lines of text. It holds averages only, no prices."""
    every = sorted({int(r.at.timestamp()) for r in releases})
    codes = sorted({r.code for r in releases}, key=lambda c: (c not in rt.BIG_FIVE, c))
    trade = cache(lambda s: rt.round_trip(bars, s))

    def once(chosen: list[Release]) -> list[Release]:
        return list({r.at: r for r in chosen}.values())  # two events in one minute are one trade

    groups = {"The big five": once([r for r in releases if r.code in rt.BIG_FIVE])}
    groups["Every release"] = once(releases)
    groups |= {c: [r for r in releases if r.code == c] for c in codes}

    @cache
    def cases(name: str, entry: str, days: int) -> list[rt.Case]:
        offset = rt.ENTRIES[entry]
        starts = [
            (int(r.at.timestamp()) + offset * 60, rt.ordinary_starts(r.at, r.tz, offset, every))
            for r in groups[name]
        ]
        return rt.make_cases(starts, trade, days)

    def money(v: float | None) -> str:
        return "-" if v is None else f"{v:+.2f}"

    def percent(v: float | None) -> str:
        return "-" if v is None else f"{v:.0%}"

    head = (
        f"  {'':<28}{'trades':>7}{'hit':>6}{'usual':>7}{'made':>8}{'extra':>8}"
        f"{'older':>8}{'newer':>8}{'miss':>9}{'worst':>9}{'dip':>9}  verdict"
    )

    def row(name: str, r: rt.Result | None) -> str:
        if r is None:
            return f"  {name:<28}{0:>7}"
        luck = "" if r.chance is None else f" (luck {r.chance:.1%}"
        luck += ")" if luck and r.extra_chance is None else ""
        luck += f", extra {r.extra_chance:.1%})" if r.extra_chance is not None else ""
        return (
            f"  {name:<28}{r.trades:>7}{percent(r.hits / r.trades):>6}{percent(r.usual_hit):>7}"
            f"{money(r.net):>8}{money(r.extra):>8}{money(r.older):>8}{money(r.newer):>8}"
            f"{money(r.typical_loss):>9}{money(r.worst):>9}{money(r.worst_dip):>9}"
            f"  {r.verdict}{luck}"
        )

    first, last = (datetime.fromtimestamp(bars.ts[i], UTC) for i in (0, -1))
    yield f"{PAIR}: {len(bars)} candles, {first:%d %b %Y} to {last:%d %b %Y}."
    yield f"{len(releases)} releases of {len(codes)} events. Pounds made on 1,000 a trade."
    yield "hit: reached +0.5%. usual: the same on ordinary days nearby. made: average a trade."
    yield "extra: made more than on ordinary days. older, newer: made in each half of the trades."
    yield "miss: typical result when +0.5% was not reached. dip: furthest down on the way."

    held = [rt.NO_LIMIT, *rt.DEADLINES]
    for entry, offset in rt.ENTRIES.items():
        for name in ("The big five", "Every release"):
            yield f"\n{name}, bought {abs(offset)} minutes {entry}"
            yield head
            for days in held:
                yield row(f"sell anyway: {label(days)}", rt.assess(cases(name, entry, days), days))

    london = ZoneInfo("Europe/London")
    day, noons = SINCE, []
    while day <= last.date():
        if day.weekday() < 5:
            at = datetime(day.year, day.month, day.day, 12, tzinfo=london)
            noons.append((int(at.timestamp()), ()))
        day += timedelta(days=1)
    yield "\nAny weekday at noon, release or not"
    yield head
    for days in held:
        result = rt.assess(rt.make_cases(noons, trade, days), days)
        yield row(f"sell anyway: {label(days)}", result)

    yield "\nHow long +0.5% took with no limit (big five, 30 minutes before)"
    waits = [c.outcome for c in cases("The big five", "before", rt.NO_LIMIT)]
    if waits:
        shares = [
            f"{sum(o.hit and o.days <= d for o in waits) / len(waits):.0%} within {text}"
            for d, text in ((1, "a day"), (7, "a week"), (28, "4 weeks"), (182, "6 months"))
        ]
        open_now = sum(not o.hit for o in waits)
        yield f"  {', '.join(shares)}. Longest {max(o.days for o in waits):.0f} days."
        yield f"  {open_now} of {len(waits)} still waiting when the prices end."

    yield "\nOne pot of 1,000 pounds through the big five, missing a release while still in"
    for entry in rt.ENTRIES:
        for days in held:
            p = rt.one_pot(cases("The big five", entry, days))
            yield (
                f"  {entry:<8}{label(days):<10}{p.trades:>4} trades, ended at {p.end:,.0f}, "
                f"lowest {p.lowest:,.0f}"
            )

    for entry in rt.ENTRIES:
        yield f"\nEach event, bought {entry}, sell anyway after 1 week"
        yield head
        for code in codes:
            yield row(code, rt.assess(cases(code, entry, 7), 7))

    yield "\nWhen to buy after a big five release (5 minutes after, sell anyway after 1 week)"
    yield head
    shift = rt.ENTRIES["after"] * 60
    kinds: dict[str, list[rt.Case]] = {
        k: []
        for k in (
            "pound jumped 0.1% or more",
            "pound fell 0.1% or more",
            "neither",
            "pound above 20 day avg",
            "pound below 20 day avg",
        )
    }
    for c in cases("The big five", "after", 7):
        # No ordinary days here: those before the release helped to make the pound high or
        # low, so comparing with them would show a difference on pure chance as well.
        c = replace(c, usual_net=None, usual_hit=None)
        move = rt.first_move(bars, c.start - shift)
        above = rt.above_average(bars, c.start)
        if move is not None:
            jump = 0 if move >= rt.JUMP else 1 if move <= -rt.JUMP else 2
            kinds[list(kinds)[jump]].append(c)
        if above is not None:
            kinds[list(kinds)[3 if above else 4]].append(c)
    for kind, chosen in kinds.items():
        yield row(kind, rt.assess(chosen, 7))

    yield "\nOther targets and a higher cost (big five, sell anyway after 1 week)"
    yield head
    variants = [(f"+{t:.2%} target", {"target": t}) for t in rt.OTHER_TARGETS]
    variants.append((f"cost {rt.HIGH_FEE:.2%} each way", {"fee": rt.HIGH_FEE}))
    for text, change in variants:
        for entry in rt.ENTRIES:
            starts = [(c.start, ()) for c in cases("The big five", entry, 7)]
            changed = rt.make_cases(starts, lambda s, c=change: rt.round_trip(bars, s, **c), 7)
            yield row(f"{text}, {entry}", rt.assess(changed, 7))

    options = {
        f"{n}, {e}, {label(d)}": (d, cases(n, e, d))
        for n in groups
        for e in rt.ENTRIES
        for d in rt.DEADLINES
    }
    pick = rt.pick_then_check(options, int(SPLIT.timestamp()))
    yield f"\nThe best of {len(options)} versions on 2017 to 2022, then on the years since"
    if pick:
        yield f"  {pick.name}"
        yield head
        yield row("2017 to 2022", pick.older)
        yield row("2023 onwards", pick.newer)
