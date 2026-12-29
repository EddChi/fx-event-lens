"""`fxlens ingest outlook`: store this week's "dollars or pounds" call, once, and fill in what
the price did after earlier calls (spec section 37). `fxlens update` runs it too.

A stored call is never changed, and a missed week stays missing: a call made up afterwards
would prove nothing. Only the prices are added later, as they become known."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import requests
from sqlalchemy import Engine, insert, select, update

from fxlens.db.models import OutlookCall
from fxlens.domain import outlook
from fxlens.domain.indicators import Dated
from fxlens.indicators import (
    ONS_SERIES,
    PRICE,
    fetch_boe,
    fetch_fred,
    read_csv,
    read_ons,
    yearly_change,
)
from fxlens.sources.http import retrying_session
from fxlens.sources.ons import OnsClient

WITHIN = 6  # days a rate may come after the wanted day, for holidays


@dataclass(frozen=True)
class OutlookFigures:
    """Percent by month."""

    us_inflation: dict[date, float]
    us_jobless: dict[date, float]
    uk_inflation: dict[date, float]
    uk_jobless: dict[date, float]


class OutlookSources:
    """The public pages it reads. No keys. Tests use a stand-in."""

    def __init__(self, session: requests.Session | None = None):
        self.session = session or retrying_session()

    def figures(self) -> OutlookFigures:
        prices = read_csv(fetch_fred(self.session, "CPIAUCNS"), "CPIAUCNS")
        jobless = read_csv(fetch_fred(self.session, "UNRATE"), "UNRATE")
        ons = OnsClient(self.session)
        uk = {name: read_ons(ons.series(uri)) for name, uri in ONS_SERIES.items()}
        return OutlookFigures(yearly_change(prices), jobless, uk["uk_inflation"], uk["uk_jobless"])

    def rates(self, since: date, until: date) -> dict[date, float]:
        """The Bank of England's GBP/USD rate by day."""
        return read_csv(fetch_boe(self.session, since, until, PRICE), PRICE)


def _due(row: OutlookCall, today: date) -> dict[str, date]:
    """The columns still empty whose day has come, with that day."""
    first = outlook.priced_from(_utc(row.decided_at))
    days = {"price": first} | {
        f"price_{n}w": first + timedelta(weeks=n) for n in outlook.CHECKS
    }  # fmt: skip
    return {name: day for name, day in days.items() if getattr(row, name) is None and day <= today}


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def ingest_outlook(engine: Engine, sources: OutlookSources, now: datetime) -> str:
    """Returns what was done, in words."""
    week = outlook.call_week(now)
    said = []
    with engine.connect() as conn:
        stored = conn.scalar(select(OutlookCall.week).where(OutlookCall.week == week))
    if stored is None:
        f = sources.figures()
        us = outlook.side(f.us_inflation, f.us_jobless, week, outlook.US_LAG)
        uk = outlook.side(f.uk_inflation, f.uk_jobless, week, outlook.UK_LAG)
        if us is None or uk is None:
            raise ValueError("no recent inflation and unemployment figures for both countries")
        view = outlook.view(us, uk)
        row = {"week": week, "view": view, "decided_at": now}
        for name, s in (("us", us), ("uk", uk)):
            row |= {f"{name}_{k}": getattr(s, k) for k in ("month", "inflation", "jobless", "pull")}
        with engine.begin() as conn:
            conn.execute(insert(OutlookCall).values(row))
        said.append(f"call for {week:%d %b %Y}: {view}")

    today = now.astimezone(outlook.LONDON).date()
    with engine.connect() as conn:
        rows = conn.execute(select(OutlookCall.__table__)).all()
    due = {r.week: d for r in rows if (d := _due(r, today))}
    if due:
        rates = Dated(sources.rates(min(day for d in due.values() for day in d.values()), today))
        filled = 0
        with engine.begin() as conn:
            for key, wanted in due.items():
                found = {name: rates.from_(day, WITHIN) for name, day in wanted.items()}
                found = {name: rate for name, rate in found.items() if rate is not None}
                if found:
                    conn.execute(update(OutlookCall).where(OutlookCall.week == key).values(found))
                    filled += len(found)
        said.append(f"{filled} of {sum(map(len, due.values()))} due prices filled in")
    return ", ".join(said) or f"call for {week:%d %b %Y} already stored"
