import csv
from datetime import UTC, date, datetime, timedelta

import pytest

from fxlens import round_trip as collect
from fxlens.domain import round_trip as rt
from fxlens.round_trip import collect_prices, load_bars, month_file

MON = int(datetime(2026, 3, 2, 12, 0, tzinfo=UTC).timestamp())
FRI = MON + 4 * rt.DAY


def bars(prices, start=MON - 300, spread=0.0):
    """One candle per price, five minutes apart, flat inside the candle."""
    return rt.Bars((start + i * 300, p, p + spread, p + spread, p + spread) for i, p in
                   enumerate(prices))  # fmt: skip


def outcome(net, hit=False, days=1.0, dip=0.0):
    return rt.Outcome(net, hit, days, dip)


def case(start, net, usual=0.0, days=1.0, dip=0.0):
    return rt.Case(start, outcome(net, net == 5, days, dip), usual, 0.5)


def test_target_is_reached_when_the_pound_falls_half_a_percent():
    b = bars([1.3, 1.31, 1.296, 1.2934, 1.28])
    o = rt.round_trip(b, MON, fee=0).by_deadline[rt.NO_LIMIT]
    assert (o.hit, o.net) == (True, 5)  # 1.3 / 1.005 = 1.29353
    assert o.days == pytest.approx(600 / rt.DAY)
    assert o.dip == pytest.approx(1000 * 1.3 / 1.31 - 1000)


def test_the_entry_ignores_the_candle_that_opens_at_that_moment():
    # Bought at 1.3, not at the 1.2 of the candle that starts at the entry, which then hits.
    assert rt.round_trip(bars([1.3, 1.2]), MON, fee=0).by_deadline[rt.NO_LIMIT].hit


def test_spread_and_fee_are_paid_at_the_deadline():
    b = bars([1.3] * 300, spread=0.0002)
    t = rt.round_trip(b, MON, fee=0.001)
    assert set(t.by_deadline) == {1, rt.NO_LIMIT}  # the data ends before a week is over
    o = t.by_deadline[1]
    assert not o.hit
    assert o.net == pytest.approx(1000 * 1.3 * 0.999**2 / 1.3002 - 1000)


def test_a_hit_after_the_deadline_does_not_count():
    b = bars([1.3] * 289 + [1.31] + [1.2] * 5)
    t = rt.round_trip(b, MON, fee=0)
    assert t.by_deadline[1].net == pytest.approx(1000 * 1.3 / 1.31 - 1000)
    assert t.by_deadline[rt.NO_LIMIT].hit


def test_no_trade_on_an_old_price():
    b = bars([1.3, 1.3])
    assert rt.round_trip(b, MON + 300 + 899, fee=0) is None  # nothing after it to sell in
    gap = rt.Bars([(MON, 1.3, 1.3, 1.3, 1.3), (MON + 3600, 1.3, 1.3, 1.3, 1.3)])
    assert rt.round_trip(gap, MON + 1200) is None


def test_deadline_on_a_weekend_moves_to_monday():
    assert rt.deadline_after(FRI, 1) == FRI + 3 * rt.DAY
    assert rt.deadline_after(FRI, 7) == FRI + 7 * rt.DAY


def test_block_search_equals_a_plain_search():
    import random

    rng = random.Random(1)
    p = [1.3]
    for _ in range(3000):
        p.append(p[-1] + rng.gauss(0, 0.0004))
    b = bars(p)
    for start in (0, 1, 255, 256, 257, 1000, 2999):
        for price in (1.29, 1.3, 1.2, 2):
            plain = next((i for i in range(start, len(p)) if p[i] <= price), None)
            assert b.first_at_or_below(price, start) == plain
        assert b.highest(start, 3001) == max(p[start:])
        stop = min(start + 700, 3001)
        assert b.highest(start, stop) == max(p[start:stop])


def test_ordinary_days_keep_the_clock_time_and_avoid_releases():
    # 11 March 2026, 08:30 New York, three days after the US clocks changed.
    release = datetime(2026, 3, 11, 12, 30, tzinfo=UTC)
    busy = datetime(2026, 3, 10, 14, 0, tzinfo=UTC)
    known = sorted(int(t.timestamp()) for t in (release, busy))
    days = [
        datetime.fromtimestamp(s, UTC)
        for s in rt.ordinary_starts(release, "America/New_York", 5, known)
    ]
    assert len(days) == 19  # 21 weekdays, less the release itself and the busy one
    assert datetime(2026, 3, 12, 12, 35, tzinfo=UTC) in days
    assert datetime(2026, 3, 6, 13, 35, tzinfo=UTC) in days  # winter time
    assert all(d.weekday() < 5 for d in days)


def test_verdicts():
    def many(net, usual=0.0, n=60):
        return [case(MON + i * 30 * rt.DAY, net + (i % 4 - 1.5), usual) for i in range(n)]

    assert rt.assess(many(3), 7).verdict == "holds up"
    assert rt.assess(many(3, usual=2.9), 7).verdict == "no better than usual"
    assert rt.assess(many(-3), 7).verdict == "loses"
    assert rt.assess(many(0), 7).verdict == "could be luck"
    assert rt.assess(many(3, n=29), 7).verdict == "too few"
    assert rt.assess(many(3), rt.NO_LIMIT).verdict == "not judged"
    assert rt.assess([], 7) is None


def test_one_pot_misses_what_starts_while_it_is_in():
    p = rt.one_pot(
        [
            case(MON, -100, days=10, dip=-200),
            case(MON + rt.DAY, 5),
            case(MON + 10 * rt.DAY, 5),
        ]
    )
    assert p.trades == 2
    assert p.end == pytest.approx(900 * 1.005)
    assert p.lowest == 800


def test_the_best_is_chosen_on_the_older_years_only():
    split = MON + 1000 * rt.DAY
    old, new = [MON + i * 20 * rt.DAY for i in range(40)], [split + i * rt.DAY for i in range(5)]
    options = {
        "a": (1, [case(s, 2) for s in old] + [case(s, -3) for s in new]),
        "b": (1, [case(s, 1) for s in old] + [case(s, 4) for s in new]),
    }
    pick = rt.pick_then_check(options, split)
    assert (pick.name, pick.older.net, pick.newer.net) == ("a", 2, -3)


class FakeOanda:
    def __init__(self):
        self.calls = 0

    def fetch_range(self, req):
        self.calls += 1
        side = {"o": "1.3", "h": "1.4", "l": "1.2", "c": "1.31"}
        candle = {"time": req.start.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"), "bid": side,
                  "ask": side, "complete": True}  # fmt: skip
        yield req, {"candles": [candle, candle | {"complete": False}]}


def test_finished_months_are_fetched_once(tmp_path):
    client, now = FakeOanda(), datetime(2017, 2, 10, tzinfo=UTC)
    assert collect_prices(tmp_path, client, now, lambda _: None) == 3
    assert collect_prices(tmp_path, client, now + timedelta(hours=1), lambda _: None) == 1
    b = load_bars(tmp_path)
    assert len(b) == 3
    assert (b.bid_c[0], b.ask_o[0], b.ask_l[0], b.ask_c[0]) == (1.31, 1.3, 1.2, 1.31)
    with month_file(tmp_path, datetime(2017, 1, 1, tzinfo=UTC)).open() as f:
        assert len(list(csv.reader(f))) == 2


def test_adp_starts_when_its_series_does(tmp_path, seeds_dir, monkeypatch):
    asked = {}
    monkeypatch.setattr(
        collect, "ingest_history", lambda e, f, code, since, *rest: asked.update({code: since})
    )
    monkeypatch.setattr(collect, "ingest_ons", lambda *args: None)
    collect.collect_dates(tmp_path, seeds_dir, None, None, date(2026, 12, 29))
    assert asked.pop("US_ADP") == date(2022, 10, 1)
    assert set(asked.values()) == {date(2017, 1, 1)}
    assert list(asked)[-1] == "US_CLAIMS"  # left out where it shares a time with the others
