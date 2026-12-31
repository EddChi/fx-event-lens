"""Pretend trades on USDC-GBP price spikes (spec section 39)."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from fxlens.api.app import create_app
from fxlens.db.models import SpikeTradeRow
from fxlens.domain.price_alerts import PriceBar
from fxlens.domain.spikes import make_order, replay
from fxlens.spikes import CATCH_UP, LATE, START, load_record, run_spikes

NORMAL = D("0.7800")
ORDER = D("0.7761")  # 0.5% below, on a price Coinbase accepts
HOUR, MIN, DAY = timedelta(hours=1), timedelta(minutes=1), timedelta(days=1)


def bar(ts, low=NORMAL, high=NORMAL, close=NORMAL):
    return PriceBar(ts, NORMAL, high, low, close)


class Market:
    """Coinbase with a trade every minute at the normal price, except where told otherwise."""

    def __init__(self):
        self.bars = {}
        self.gaps = []
        self.asked = []

    def at(self, ts, **prices):
        self.bars[ts] = bar(ts, **prices)

    def __call__(self, product, start, end):
        assert product == "USDC-GBP" and end - start <= timedelta(minutes=300)
        self.asked.append((start, end))
        n = int((end - start) / MIN)
        times = [start + i * MIN for i in range(n)]
        return [
            self.bars.get(t) or bar(t) for t in times if not any(a <= t < b for a, b in self.gaps)
        ]


def run(engine, market, now, sent=None, **kw):
    return run_spikes(engine, None if sent is None else sent.append, market, now, **kw)


def spike(market, at, back=5):
    market.at(at, low=D("0.7740"))
    market.at(at + back * MIN, high=NORMAL + D("0.0001"))


def test_order_is_half_a_percent_below_the_median_on_a_price_coinbase_accepts():
    order = make_order(START, [D("0.7790")] * 5 + [NORMAL] * 20 + [D("0.6000")] * 5)
    assert (order.normal, order.price) == (NORMAL, ORDER)
    assert make_order(START, [NORMAL] * 9) is None  # too few to call anything normal


def test_a_spike_is_bought_and_sold_back_at_normal(engine):
    market, sent = Market(), []
    spike(market, START + 2 * HOUR + 10 * MIN)
    run(engine, market, START + 3 * HOUR, sent)
    with engine.connect() as conn:
        (trade,) = load_record(conn).trades
    assert (trade.buy_price, trade.target, trade.sell_price) == (ORDER, NORMAL, NORMAL)
    assert trade.sold_at - trade.bought_at == 5 * MIN and trade.reached
    assert trade.profit == D("5.01")  # 1000 x 0.7800 / 0.7761, less 0.001% each way
    assert sent == [
        "Spike trades (pretend): USDC-GBP on Coinbase\n\n"
        "Bought at 0.7761 at 02:10 on Wed 30 Dec, sold at 0.7800 at 02:15 on Wed 30 Dec, "
        "back at normal.\nResult +£5.01 on £1,000.\n\n"
        "Record since 30 Dec: 1 trade, 1 made money, +£5.01 in all."
    ]
    assert run(engine, market, START + 3 * HOUR + 5 * MIN, sent) == [] and len(sent) == 1


@pytest.mark.parametrize("low, filled", [("0.7761", 0), ("0.7758", 0), ("0.7757", 1)])
def test_touching_the_order_is_not_enough(engine, low, filled):
    market = Market()
    market.at(START + 90 * MIN, low=D(low))
    run(engine, market, START + 2 * HOUR)
    with engine.connect() as conn:
        assert len(load_record(conn).trades) == filled


def test_selling_needs_a_later_minute_and_one_tick_more():
    warm = [bar(START - (30 - i) * MIN) for i in range(30)]
    both = bar(START, low=D("0.7740"), high=D("0.7900"))  # which came first is unknown
    touch = [bar(START + i * MIN) for i in range(1, 5)]
    out = replay([*warm, both, *touch], START, START + 5 * MIN, None)
    assert out.open is not None and out.closed == []


def test_sold_at_the_last_price_after_24_hours():
    low = D("0.7700")
    warm = [bar(START - (30 - i) * MIN) for i in range(30)]
    fall = [bar(START + i * MIN, low, low, low) for i in range(24 * 60 + 5)]
    out = replay([*warm, *fall], START, START + 24 * HOUR + 5 * MIN, None)
    (trade,) = out.closed
    assert (trade.sold_at, trade.sell_price, trade.reached) == (START + DAY, low, False)
    assert trade.profit == D("-7.88")
    assert out.open is None  # the order has followed the price down


def test_cutting_the_time_into_passes_changes_nothing(tmp_path, engine):
    def market():
        m = Market()
        spike(m, START + 65 * MIN)
        spike(m, START + 5 * HOUR + 59 * MIN, back=3)
        spike(m, START + 9 * HOUR, back=200)
        m.gaps = [(START + 3 * HOUR, START + 4 * HOUR + 30 * MIN)]
        return m

    whole = market()
    fetched = whole("USDC-GBP", START - 2 * HOUR, START)
    for h in range(0, 16, 4):
        fetched += whole("USDC-GBP", START + h * HOUR, START + (h + 4) * HOUR)
    expected = replay(fetched, START, START + 16 * HOUR, None)
    assert len(expected.closed) == 3
    sent, now, source = [], START, market()
    while now < START + 16 * HOUR + 2 * MIN:
        now += 7 * MIN
        run(engine, source, min(now, START + 16 * HOUR + 2 * MIN), sent)
    with engine.connect() as conn:
        record = load_record(conn)
    assert record.trades == expected.closed and record.order == expected.order
    assert len([m for m in sent if "Result" in m]) == 3


def test_an_open_trade_is_announced_then_its_result(engine):
    market, sent = Market(), []
    spike(market, START + HOUR, back=30)
    run(engine, market, START + HOUR + 5 * MIN, sent)
    assert "Waiting to sell at 0.7800" in sent[0] and "Record" not in sent[0]
    run(engine, market, START + 2 * HOUR, sent)
    assert len(sent) == 2 and "Result +£5.01" in sent[1]
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(SpikeTradeRow)) == 1


def test_a_failed_message_is_tried_again(engine):
    market, sent = Market(), []
    spike(market, START + HOUR)

    def broken(_text):
        raise RuntimeError("no signal")

    with pytest.raises(RuntimeError):
        run_spikes(engine, broken, market, START + 2 * HOUR)
    with engine.connect() as conn:
        assert load_record(conn).checked_to is None
    run(engine, market, START + 2 * HOUR, sent)
    assert len(sent) == 1


def test_a_machine_that_was_off_catches_up_without_old_messages(engine):
    market, sent = Market(), []
    spike(market, START + HOUR)
    now = START + 3 * DAY
    for _ in range(4):
        run(engine, market, now, sent)
    with engine.connect() as conn:
        record = load_record(conn)
    assert record.checked_to == now - 2 * MIN and len(record.trades) == 1 and sent == []


def test_waits_for_candles_coinbase_has_not_published(engine):
    market = Market()
    market.gaps = [(START + HOUR, START + 9 * DAY)]
    run(engine, market, START + 2 * HOUR)
    run(engine, market, START + 3 * HOUR)
    with engine.connect() as conn:
        assert load_record(conn).checked_to == START + HOUR  # not past the last candle
    run(engine, market, START + 3 * DAY)  # but a whole empty day is not waited for
    with engine.connect() as conn:
        assert load_record(conn).checked_to == START + HOUR + CATCH_UP


def test_a_quiet_pass_leaves_the_last_hours_to_the_alerts(engine):
    market, sent = Market(), []
    now = START + 12 * HOUR
    spike(market, now - 3 * HOUR)
    run(engine, market, now, min_age=LATE)
    with engine.connect() as conn:
        assert load_record(conn).trades == []
    run(engine, market, now, sent)
    assert len(sent) == 1


def test_dry_run_stores_nothing(engine):
    market = Market()
    spike(market, START + HOUR)
    assert len(run(engine, market, START + 2 * HOUR, dry_run=True)) == 1
    with engine.connect() as conn:
        assert load_record(conn).checked_to is None


def test_nothing_before_the_start_and_one_request_a_pass(engine):
    market = Market()
    assert run(engine, market, START) == [] and market.asked == []
    run(engine, market, START + HOUR)
    market.asked.clear()
    run(engine, market, START + HOUR + 55 * MIN)
    assert len(market.asked) == 1


def test_api(engine):
    with TestClient(create_app(engine)) as client:
        empty = client.get("/api/paper/spikes").json()
        assert empty["checked_to"] is None and empty["trades"] == [] and empty["order"] is None
        market = Market()
        spike(market, START + HOUR)
        market.at(START + 2 * HOUR, low=D("0.7740"))
        run(engine, market, START + 2 * HOUR - 10 * MIN)
        assert client.get("/api/paper/spikes").json()["order"]["price"] == 0.7761
        run(engine, market, START + 2 * HOUR + 10 * MIN)
        body = client.get("/api/paper/spikes").json()
        assert body["order"] is None  # the money is in the open trade
        assert [t["profit"] for t in body["trades"]] == [None, 5.01]
