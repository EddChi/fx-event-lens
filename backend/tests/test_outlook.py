from datetime import UTC, date, datetime, timedelta

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import select

from fxlens.api.app import create_app
from fxlens.db.models import OutlookCall
from fxlens.domain import indicators as ind
from fxlens.domain import outlook
from fxlens.outlook import OutlookFigures, ingest_outlook

WED = datetime(2026, 12, 30, 9, 37, tzinfo=UTC)


def monthly(value, last=(2026, 11)):
    """One figure for every month since 2020."""
    end = date(*last, 1)
    months = [date(y, m, 1) for y in range(2020, 2028) for m in range(1, 13)]
    return {m: value for m in months if m <= end}


class Pages:
    """Inflation of the US against the UK's 3%, equal unemployment, and GBP/USD by day."""

    def __init__(self, us=4.0, rates=None):
        self.us, self.prices = us, rates or {}
        self.asked = 0

    def figures(self):
        self.asked += 1
        return OutlookFigures(monthly(self.us), monthly(4.0), monthly(3.0), monthly(5.0, (2026, 9)))

    def rates(self, since, until):
        return {d: p for d, p in self.prices.items() if since <= d <= until}


def rows(engine):
    with engine.connect() as conn:
        return conn.execute(select(OutlookCall.__table__).order_by(OutlookCall.week)).all()


def page(engine):
    with TestClient(create_app(engine)) as client:
        return client.get("/api/outlook").json()


def test_a_call_is_stored_once_and_never_changed(engine):
    said = ingest_outlook(engine, Pages(), WED)
    assert said.startswith("call for 30 Dec 2026: dollars")
    later = Pages(us=1.0)  # revised figures would now say pounds
    ingest_outlook(engine, later, WED + timedelta(days=2))
    assert later.asked == 0
    [row] = rows(engine)
    assert (row.view, row.us_pull, row.uk_pull) == ("dollars", 6, 4.5)
    assert (row.us_month, row.uk_month) == (date(2026, 10, 1), date(2026, 9, 1))


def test_a_missed_week_stays_missing(engine):
    ingest_outlook(engine, Pages(), WED)
    ingest_outlook(engine, Pages(), WED + timedelta(weeks=2))
    assert [r.week for r in rows(engine)] == [date(2026, 12, 30), date(2027, 1, 13)]


def test_prices_are_filled_in_when_their_day_has_come(engine):
    first = date(2026, 12, 30)
    # The rate four weeks on is a day late, as after a holiday.
    prices = {first: 1.30, first + timedelta(weeks=4, days=1): 1.25}
    ingest_outlook(engine, Pages(rates=prices), WED)
    assert (float(rows(engine)[0].price), rows(engine)[0].price_4w) == (1.3, None)
    ingest_outlook(engine, Pages(rates=prices), WED + timedelta(weeks=4))
    assert rows(engine)[0].price_4w is None  # not out yet
    ingest_outlook(engine, Pages(rates=prices), WED + timedelta(weeks=4, days=2))
    assert float(rows(engine)[0].price_4w) == 1.25
    assert rows(engine)[0].price_13w is None


def test_the_call_is_kept_when_the_rates_cannot_be_read(engine):
    class Down(Pages):
        def rates(self, since, until):
            raise requests.ConnectionError("down")

    with pytest.raises(requests.ConnectionError):
        ingest_outlook(engine, Down(), WED)
    assert len(rows(engine)) == 1


def test_old_figures_give_no_call(engine):
    class Old(Pages):
        def figures(self):
            old = monthly(4.0, (2026, 3))
            return OutlookFigures(old, old, old, old)

    with pytest.raises(ValueError, match="no recent"):
        ingest_outlook(engine, Old(), WED)
    assert rows(engine) == []


def test_a_call_after_the_4pm_rate_starts_from_the_next_day():
    assert outlook.priced_from(datetime(2026, 12, 30, 15, 59, tzinfo=UTC)) == date(2026, 12, 30)
    assert outlook.priced_from(datetime(2026, 12, 30, 16, 0, tzinfo=UTC)) == date(2026, 12, 31)
    assert outlook.priced_from(datetime(2026, 7, 1, 15, 0, tzinfo=UTC)) == date(2026, 7, 2)  # BST


def test_a_week_runs_from_wednesday_to_tuesday():
    assert outlook.call_week(datetime(2026, 12, 29, 12, tzinfo=UTC)) == date(2026, 12, 23)
    assert outlook.call_week(WED) == date(2026, 12, 30)


def test_right_follows_the_dollar():
    assert outlook.right("dollars", 1.30, 1.25) is True
    assert outlook.right("pounds", 1.30, 1.25) is False
    assert outlook.right("neither", 1.30, 1.25) is None
    assert outlook.right("dollars", 1.30, None) is None


def test_the_same_view_as_the_study():
    """The page must follow the rule that was tested."""
    us_i, us_u = monthly(4.0), monthly(4.0)
    uk_i, uk_u = monthly(3.0), monthly(5.0)
    us_i[date(2026, 8, 1)] = 1.0  # one month that says pounds
    days = ind.wednesdays(date(2026, 9, 1), date(2026, 12, 30))

    def known(pulls, months):
        shift = {m.year * 12 + m.month - 1 + months: v for m, v in pulls.items()}
        return ind.Dated({date(k // 12, k % 12 + 1, 1): v for k, v in shift.items()})

    us, uk = known(ind.policy_pull(us_i, us_u), 2), known(ind.policy_pull(uk_i, uk_u), 3)
    empty = ind.Dated({})
    tested = ind.views(ind.Figures(empty, empty, empty, us, uk, empty), days)["economy"]
    shown = [
        outlook.view(outlook.side(us_i, us_u, d, 2), outlook.side(uk_i, uk_u, d, 3)) for d in days
    ]
    assert shown == [{1: "dollars", -1: "pounds"}[v] for v in tested]
    assert set(shown) == {"dollars", "pounds"}


def test_api_shows_the_call_its_checks_and_the_live_score(engine):
    first = date(2026, 12, 30)
    pages = Pages(rates={first: 1.30, first + timedelta(weeks=4): 1.25})
    empty = page(engine)
    assert (empty["since"], empty["calls"]) == (None, [])

    ingest_outlook(engine, pages, WED)
    ingest_outlook(engine, pages, WED + timedelta(weeks=4, days=1))
    body = page(engine)
    assert body["since"] == "2026-05-06"  # the call began before the record did
    old = body["calls"][-1]
    assert (old["week"], old["view"], old["us"]["pull"]) == ("2026-12-30", "dollars", 6)
    assert old["checks"][0]["dollar"] == pytest.approx(0.04)
    assert old["checks"][0]["right"] is True
    assert old["checks"][1] == {"weeks": 13, "due": "2027-03-31", "dollar": None, "right": None}
    four, thirteen = body["hit_rates"]
    assert (four["right"], four["live_right"], four["live_of"]) == (0.55, 1, 1)
    assert (thirteen["right"], thirteen["live_of"]) == (0.60, 0)
    assert body["history"][0] == {"start": "2026-05-06", "view": "dollars", "dollar": None}


def test_a_changed_view_starts_a_new_run(engine):
    ingest_outlook(engine, Pages(), WED)
    ingest_outlook(engine, Pages(us=1.0), WED + timedelta(weeks=1))
    body = page(engine)
    assert (body["calls"][0]["view"], body["since"]) == ("pounds", "2027-01-06")
