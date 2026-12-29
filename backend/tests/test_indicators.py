import random
from datetime import date, timedelta

import pytest
import responses

from fxlens import indicators as collect
from fxlens.domain import indicators as ind
from fxlens.sources.ons import BASE_URL

W = date(2020, 1, 1)  # a Wednesday


def test_a_value_is_used_only_from_the_day_it_is_known():
    d = ind.Dated({W: 1.0, W + timedelta(days=7): 2.0})
    assert d.on(W - timedelta(days=1), 10) is None
    assert d.on(W + timedelta(days=6), 10) == 1.0
    assert d.on(W + timedelta(days=30), 10) is None  # too old


def test_a_closed_day_uses_the_next_price():
    d = ind.Dated({W + timedelta(days=1): 1.3})
    assert d.from_(W, 6) == 1.3
    assert d.from_(W - timedelta(days=9), 6) is None


def test_dollars_gain_when_the_pound_falls():
    price = ind.Dated({W: 1.30, W + timedelta(weeks=1): 1.25})
    assert ind.dollar_gains(price, [W, W + timedelta(weeks=1)], 1) == [pytest.approx(0.04), None]


def figures(**changes):
    days = [W - timedelta(days=n) for n in range(1300)]
    flat = {
        "price": ind.Dated({d: 1.3 for d in days}),
        **{
            n: ind.Dated({d: 1.0 for d in days})
            for n in ("us_rate", "uk_rate", "us_policy", "uk_policy", "funds")
        },
    }
    return ind.Figures(**{**flat, **changes})


def series(now, before, since_days):
    return ind.Dated(
        {W - timedelta(days=n): now if n <= since_days else before for n in range(1300)}
    )


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"us_rate": series(2, 2, 0)}, "rate_gap"),
        ({"us_rate": series(2, 1, 30)}, "rate_move"),
        ({"us_policy": series(2, 2, 0)}, "economy"),
        ({"price": series(1.2, 1.3, 30)}, "trend_year"),
        ({"price": series(1.2, 1.3, 30)}, "trend_quarter"),
        ({"funds": series(0.5, 1, 10)}, "funds"),
        ({"funds": series(0.5, 1, 10)}, "funds_move"),
    ],
)
def test_each_indicator_says_dollars_when_it_should(change, name):
    assert ind.views(figures(**change), [W])[name] == [1]
    assert ind.views(figures(), [W])[name] == [0]


def test_todays_price_is_not_used_for_todays_view():
    assert ind.views(figures(price=series(1.2, 1.3, 0)), [W])["trend_quarter"] == [0]


def test_policy_pull_follows_inflation_and_unemployment():
    months = [date(2010 + i // 12, i % 12 + 1, 1) for i in range(60)]
    jobless = dict.fromkeys(months, 5.0)
    assert ind.policy_pull({months[-1]: 2.0}, jobless) == {months[-1]: 3.0}
    jobless[months[-1]] = 11.0  # average 5.1
    assert ind.policy_pull({months[-1]: 2.0}, jobless)[months[-1]] == pytest.approx(-2.9)


def test_pot_pays_costs_and_only_holds_dollars_when_told():
    assert ind.pot([-1] * 52, [0.01] * 52, 1) == 0
    assert ind.pot([1] * 52, [0.0] * 52, 1, cost=0.01) == pytest.approx(-0.01)
    # Looked at every 2 weeks, so a view of a single week is held for two or missed.
    ends = ind.pot([1, -1], [0.1, 0.1], 2, cost=0)
    assert ends == pytest.approx((1.21**26 - 1 + 0) / 2)


def test_assess_finds_a_planted_edge_and_matches_a_slow_count():
    rng = random.Random(1)
    view = [rng.choice((1, -1, 0)) for _ in range(300)]
    gains = [rng.gauss(0, 0.01) + 0.005 * v for v in view]
    r = ind.assess(view, gains)
    ups = [g for v, g in zip(view, gains, strict=True) if v == 1]
    downs = [g for v, g in zip(view, gains, strict=True) if v == -1]
    assert r.edge == pytest.approx(sum(ups) / len(ups) - sum(downs) / len(downs))
    assert r.chance < 0.01
    against = ind.assess([-v for v in view], gains)
    assert against.chance > 0.99


def test_an_indicator_that_never_changes_gets_no_answer():
    assert ind.assess([1] * 300, [0.01] * 300).chance is None


def test_forecast_error_against_no_change():
    old = ([1, -1], [0.01, -0.01])
    assert ind.better_than_no_change(old, ([1, -1], [0.01, -0.01])) == pytest.approx(1)
    assert ind.better_than_no_change(old, ([1, -1], [-0.01, 0.01])) == pytest.approx(-3)


def test_both_date_styles_are_read_and_gaps_left_out():
    assert collect.read_csv("DATE,X\n02 Jan 1975,2.3\n03 Jan 1975,\n", "X") == {
        date(1975, 1, 2): 2.3
    }
    assert collect.read_csv("observation_date,X\n1975-01-02,.\n1975-01-03,1\n", "X") == {
        date(1975, 1, 3): 1
    }


def position(day, long=30, short=10):
    return {
        "report_date_as_yyyy_mm_dd": f"{day}T00:00:00.000",
        "open_interest_all": "100",
        "noncomm_positions_long_all": str(long),
        "noncomm_positions_short_all": str(short),
    }


def test_positions_count_from_the_next_wednesday_or_later_after_a_shutdown():
    d = collect.funds_known([position("2020-01-07"), position("2025-10-07")])
    assert d.days == [date(2020, 1, 15), date(2025, 12, 31)]
    assert d.values[0] == pytest.approx(0.2)


@responses.activate
def test_collect_names_itself_only_to_the_bank_and_saves_every_file(tmp_path):
    for url in (collect.BOE, collect.FRED, collect.CFTC):
        responses.get(url, body="[]")
    responses.get(f"{BASE_URL}/data", json={"months": []})
    files = collect.collect(tmp_path / "indicators", W)
    assert sorted(p.name for p in (tmp_path / "indicators").iterdir()) == sorted(files)
    names = {c.request.url.split("/")[2]: c.request.headers["User-Agent"] for c in responses.calls}
    assert names.pop("www.bankofengland.co.uk") == "fxlens"
    assert all(n.startswith("python-requests") for n in names.values())
