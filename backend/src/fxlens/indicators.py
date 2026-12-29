"""`fxlens ingest indicators` and `fxlens study indicators`: fetch the public figures for
domain/indicators.py, and print the answer (spec section 37).

No keys needed. Everything stays in data/indicators/, apart from the app's database."""

import csv
import io
import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from fxlens.domain import indicators as ind
from fxlens.sources.http import retrying_session
from fxlens.sources.ons import OnsClient, add_months, parse_months

BOE = "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
PRICE, UK_RATE = "XUDLUSS", "IUDSNZC"  # GBP/USD at 4pm London; 5 year gilt, zero coupon
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_SERIES = ("DGS5", "CPIAUCNS", "UNRATE")
CFTC = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"  # futures only, "legacy"
CFTC_POUND = "096742"
ONS_SERIES = {
    "uk_inflation": "/economy/inflationandpriceindices/timeseries/d7g7/mm23",
    "uk_jobless": "/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
}
# Reports held up by US government shutdowns: positions from, to, and the day by which all
# of them were certainly out. The late days are rounded up.
LATE_REPORTS = (
    (date(1995, 12, 19), date(1996, 1, 23), date(1996, 2, 7)),
    (date(2013, 10, 1), date(2013, 10, 22), date(2013, 11, 6)),
    (date(2018, 12, 24), date(2019, 3, 5), date(2019, 3, 13)),
    (date(2025, 9, 30), date(2025, 12, 23), date(2025, 12, 31)),
)


def folder(root: Path) -> Path:
    return root / "data" / "indicators"


def _get(session: requests.Session, url: str, params: dict, headers: dict | None = None) -> str:
    resp = session.get(url, params=params, headers=headers, timeout=60)
    resp.raise_for_status()
    return resp.text


def fetch_boe(session: requests.Session, since: date, until: date, *series: str) -> str:
    """Daily series from the Bank of England's database, as CSV."""
    params = {
        "csv.x": "yes",
        "Datefrom": f"{since:%d/%b/%Y}",
        "Dateto": f"{until:%d/%b/%Y}",
        "SeriesCodes": ",".join(series),
        "CSVF": "TN",
        "UsingCodes": "Y",
        "VPD": "Y",
        "VFD": "N",
    }
    # The Bank refuses the default name of Python requests. FRED only takes that one.
    return _get(session, BOE, params, {"User-Agent": "fxlens"})


def fetch_fred(session: requests.Session, series: str) -> str:
    return _get(session, FRED, {"id": series})


def collect(where: Path, today: date, session: requests.Session | None = None) -> list[str]:
    """Fetch every file again. Each is written only once all of it has arrived."""
    session = session or retrying_session()
    where.mkdir(parents=True, exist_ok=True)

    files = {
        "boe.csv": fetch_boe(session, date(1980, 1, 1), today, PRICE, UK_RATE),
        "cftc.json": _get(
            session,
            CFTC,
            {
                "$where": f"cftc_contract_market_code='{CFTC_POUND}'",
                "$select": "report_date_as_yyyy_mm_dd,open_interest_all,"
                "noncomm_positions_long_all,noncomm_positions_short_all",
                "$order": "report_date_as_yyyy_mm_dd",
                "$limit": "50000",
            },
        ),
    }
    files |= {f"{s}.csv": fetch_fred(session, s) for s in FRED_SERIES}
    ons = OnsClient(session)
    files |= {f"{n}.json": json.dumps(ons.series(uri)) for n, uri in ONS_SERIES.items()}
    for name, text in files.items():
        (where / name).write_text(text, encoding="utf-8")
    return list(files)


def read_csv(text: str, column: str) -> dict[date, float]:
    """A dated CSV from the Bank ("02 Jan 1975") or FRED ("1975-01-02"), without the gaps."""
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        day, value = next(iter(row.values())), row[column]
        if value not in ("", "."):
            is_iso = day[4:5] == "-"
            when = date.fromisoformat(day) if is_iso else datetime.strptime(day, "%d %b %Y").date()
            out[when] = float(value)
    return out


def read_ons(payload: dict) -> dict[date, float]:
    return {m: float(v) for m, v in parse_months(payload).items()}


def yearly_change(index: dict[date, float]) -> dict[date, float]:
    return {
        m: (v / index[before] - 1) * 100
        for m, v in index.items()
        if (before := add_months(m, -12)) in index
    }


def known(monthly: dict[date, float], months: int) -> ind.Dated:
    """A month's figure counts as known from the first of the month `months` later."""
    return ind.Dated({add_months(m, months): v for m, v in monthly.items()})


def funds_known(rows: list[dict]) -> ind.Dated:
    """Positions are for a Tuesday and come out that Friday, or on Monday after a holiday.
    Counted as known 8 days on, the Wednesday of the next week."""
    out = {}
    for r in rows:
        day = date.fromisoformat(r["report_date_as_yyyy_mm_dd"][:10])
        net = float(r["noncomm_positions_long_all"]) - float(r["noncomm_positions_short_all"])
        out_by = [late for a, b, late in LATE_REPORTS if a <= day <= b]
        out[max([day + timedelta(days=8), *out_by])] = net / float(r["open_interest_all"])
    return ind.Dated(out)


def load(where: Path) -> ind.Figures:
    def text(name: str) -> str:
        return (where / name).read_text(encoding="utf-8")

    def monthly(name: str) -> dict[date, float]:
        return read_ons(json.loads(text(name)))

    us_inflation = yearly_change(read_csv(text("CPIAUCNS.csv"), "CPIAUCNS"))
    us = ind.policy_pull(us_inflation, read_csv(text("UNRATE.csv"), "UNRATE"))
    uk = ind.policy_pull(monthly("uk_inflation.json"), monthly("uk_jobless.json"))
    return ind.Figures(
        price=ind.Dated(read_csv(text("boe.csv"), PRICE)),
        us_rate=ind.Dated(read_csv(text("DGS5.csv"), "DGS5")),
        uk_rate=ind.Dated(read_csv(text("boe.csv"), UK_RATE)),
        us_policy=known(us, 2),
        uk_policy=known(uk, 3),  # UK unemployment is the middle of three months
        funds=funds_known(json.loads(text("cftc.json"))),
    )


def report(f: ind.Figures) -> Iterator[str]:
    """The answer as lines of text."""
    last = f.price.days[-1]
    found = ind.study(f, last)

    def percent(v: float | None, signed: bool = False) -> str:
        return "-" if v is None else f"{v:+.2%}" if signed else f"{v:.0%}"

    def side(r: ind.Result, pot: float) -> str:
        luck = "-" if r.chance is None else f"{r.chance:.1%}"
        return (
            f"{r.weeks:>6}{percent(r.dollars):>6}{percent(r.right):>7}{percent(r.usual):>7}"
            f"{percent(r.edge, True):>9}{luck:>7}{percent(pot, True):>9}"
        )

    yield f"GBP/USD every Wednesday from {ind.OLDER_FROM:%b %Y} to {last:%d %b %Y}."
    yield f"Older years: before {ind.HELD_BACK_FROM:%Y}. Held back: since."
    yield "said $: weeks it said dollars. right: the dollar then went the way it said."
    yield "usual: the same when the indicator is slid along the years, so by luck."
    yield "edge: the dollar's gain after 'dollars' minus after 'pounds'. luck: chance of that."
    yield "pot: yearly growth, in dollars when it says so, else in pounds, after 0.05% each way."
    yield "error: how much closer than guessing 'no change' in the held-back years."
    head = f"{'weeks':>6}{'said$':>6}{'right':>7}{'usual':>7}{'edge':>9}{'luck':>7}{'pot':>9}"
    for horizon in ind.HORIZONS:
        yield f"\n{horizon} week{'s' if horizon > 1 else ''} ahead"
        for title in ("Older years", "Held back"):
            yield f"  {title:<45}{head}" + (f"{'error':>9}" if title == "Held back" else "")
            for v in (v for v in found if v.horizon == horizon):
                older = title == "Older years"
                line = side(v.older, v.older_pot) if older else side(v.newer, v.newer_pot)
                line += "" if older else f"{percent(v.forecast, True):>9}"
                passed = v.passed_older if older else v.holds_up
                note = ("  goes through" if older else "  HOLDS UP") if passed else ""
                yield f"  {ind.NAMES[v.name]:<45}{line}{note}"

    weeks = ind.wednesdays(ind.OLDER_FROM, last)
    weekly = ind.dollar_gains(f.price, weeks, 1)
    for title, chosen in (
        ("older years", [g for w, g in zip(weeks, weekly, strict=True) if w < ind.HELD_BACK_FROM]),
        ("held back", [g for w, g in zip(weeks, weekly, strict=True) if w >= ind.HELD_BACK_FROM]),
    ):
        gains = [g for g in chosen if g is not None]
        always = ind.pot([1] * len(gains), gains, 1)
        yield f"\nAlways in dollars, {title}: {percent(always, True)} a year."
    names = [f"{ind.NAMES[v.name]}, {v.horizon} weeks" for v in found if v.holds_up]
    passed = sum(v.passed_older for v in found)
    yield f"\n{passed} of {len(found)} went through on the older years."
    yield f"Held up on the years held back: {'; '.join(names) or 'none'}."
