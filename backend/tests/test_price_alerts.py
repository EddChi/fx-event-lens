"""Price alerts: when they go off, what they send, and their addresses (spec section 37)."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
import requests
import responses
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from fxlens.api.app import create_app, get_now
from fxlens.domain.price_alerts import Level, Move, PriceBar, first_hit
from fxlens.price_alerts import (
    LOOKBACK,
    MAX_ALERTS,
    add_alert,
    delete_alert,
    list_alerts,
    market_minutes,
    run_price_alerts,
)
from fxlens.sources.coinbase import MAX_CANDLES, CoinbaseClient, parse_minutes
from fxlens.sources.oanda import OandaClient
from fxlens.sources.telegram import TelegramError

FIXTURES = Path(__file__).parent / "fixtures"
T = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
CANDLES = "https://api.exchange.coinbase.com/products/USDC-GBP/candles"


def at(minute: int) -> datetime:
    return T + timedelta(minutes=minute)


def bar(minute: int, open_, high=None, low=None, close=None) -> PriceBar:
    o = D(str(open_))
    return PriceBar(at(minute), o, *(o if v is None else D(str(v)) for v in (high, low, close)))


# When an alert goes off


def test_a_level_is_reached_by_the_high_or_low_of_a_minute():
    spike = [bar(0, 0.7800), bar(1, 0.7801, high=0.7850, close=0.7801), bar(2, 0.7800)]
    hit = first_hit(Level("up", D("0.7840")), spike)
    assert hit is not None and (hit.ts, hit.price) == (at(1), D("0.7840"))
    assert first_hit(Level("up", D("0.7850")), spike) is not None  # touching counts
    assert first_hit(Level("up", D("0.7851")), spike) is None
    assert first_hit(Level("down", D("0.7790")), spike) is None


@pytest.mark.parametrize(
    ("direction", "goes_off"), [("up", True), ("down", False), ("either", True)]
)
def test_a_jump_inside_one_minute_is_seen(direction, goes_off):
    bars = [bar(0, 1.0), bar(1, 1.0, high=1.005, close=1.0)]
    hit = first_hit(Move(direction, D("0.5"), 15), bars)
    assert (hit is not None) == goes_off
    if hit:
        assert (hit.ts, hit.price, hit.start) == (at(1), D("1.005"), D("1.0"))


def test_a_fall_is_measured_from_the_highest_price():
    bars = [bar(0, 1.0, high=1.002), bar(1, 1.0), bar(2, 0.998, low=0.9969)]
    hit = first_hit(Move("either", D("0.5"), 15), bars)
    assert hit is not None and (hit.price, hit.start) == (D("0.9969"), D("1.002"))


def test_a_move_slower_than_the_time_does_not_count():
    slow = [bar(m, 1 + m * 0.0001) for m in range(61)]  # 0.6% in an hour
    assert first_hit(Move("up", D("0.5"), 15), slow) is None
    hit = first_hit(Move("up", D("0.5"), 60), slow)
    assert hit is not None and hit.ts == at(50)


def test_the_high_and_low_of_one_minute_are_not_a_move():
    # Which came first is unknown: neither is 0.5% from the open.
    assert first_hit(Move("either", D("0.5"), 15), [bar(0, 1.0, high=1.003, low=0.997)]) is None


# A pass


class Prices:
    """Stands in for the markets, and remembers what was asked for."""

    def __init__(self, bars, broken=()):
        self.bars, self.broken, self.asked = bars, broken, []

    def __call__(self, market, start, end):
        self.asked.append((market, start, end))
        if market in self.broken:
            raise requests.ConnectionError("down")
        return [b for b in self.bars if start <= b.ts < end]


def test_a_level_sends_one_message_and_is_done(engine: Engine):
    add_alert(engine, "USDC-GBP", Level("up", D("0.784")), T)
    prices = Prices([bar(0, 0.78), bar(3, 0.7801, high=0.7850, close=0.7802), bar(4, 0.7803)])
    sent: list[str] = []
    assert run_price_alerts(engine, sent.append, prices, at(2)) == []
    run_price_alerts(engine, sent.append, prices, at(5))
    assert sent == [
        "Price alert: USDC-GBP on Coinbase rose to 0.7840\n\n"
        "When: 12:03 UK time, Wed 30 Dec\nLatest price: 0.7803 at 12:04\n\n"
        "This alert is now done."
    ]
    run_price_alerts(engine, sent.append, prices, at(10))
    assert len(sent) == 1 and len(prices.asked) == 2  # nothing waiting, so nothing is fetched
    with engine.connect() as conn:
        (saved,) = list_alerts(conn)
    assert saved.done and saved.last_hit_at == at(3)


def test_a_move_starts_again_after_its_message(engine: Engine):
    add_alert(engine, "GBP_USD", Move("either", D("0.5"), 15), T)
    prices = Prices([bar(0, 1.34), bar(3, 1.34, high=1.348, close=1.347), bar(4, 1.347)])
    sent: list[str] = []
    run_price_alerts(engine, sent.append, prices, at(5))
    run_price_alerts(engine, sent.append, prices, at(10))
    assert len(sent) == 1
    assert sent[0].startswith(
        "Price alert: GBP/USD rose 0.60% within 15 min, from 1.3400 to 1.3480\n"
    )
    assert "done" not in sent[0]
    prices.bars += [bar(11, 1.347), bar(12, 1.34)]  # and back down again
    run_price_alerts(engine, sent.append, prices, at(15))
    assert len(sent) == 2 and "fell 0.52%" in sent[1]


def test_prices_from_before_the_alert_was_saved_do_not_count(engine: Engine):
    add_alert(engine, "GBP_USD", Level("up", D("1.35")), T + timedelta(seconds=20))
    prices = Prices([bar(-1, 1.36), bar(0, 1.36, close=1.34), bar(1, 1.34)])
    assert run_price_alerts(engine, None, prices, at(5)) == []
    assert prices.asked[0][1] == at(1)


def test_a_pass_never_asks_for_more_than_coinbase_gives(engine: Engine):
    assert LOOKBACK <= timedelta(minutes=MAX_CANDLES)
    add_alert(engine, "USDC-GBP", Level("up", D("1")), T - timedelta(days=9))
    prices = Prices([])
    now = T + timedelta(seconds=30)
    assert run_price_alerts(engine, None, prices, now) == []
    (_, start, end) = prices.asked[0]
    assert end - start <= LOOKBACK


def test_a_failed_send_or_a_dry_run_leaves_the_alert_waiting(engine: Engine):
    add_alert(engine, "GBP_USD", Level("down", D("1.33")), T)
    prices = Prices([bar(1, 1.32)])

    def down(_text):
        raise TelegramError("sendMessage: HTTP 502")

    with pytest.raises(TelegramError):
        run_price_alerts(engine, down, prices, at(5))
    assert len(run_price_alerts(engine, None, prices, at(5))) == 1
    sent: list[str] = []
    run_price_alerts(engine, sent.append, prices, at(6))
    assert len(sent) == 1


@pytest.mark.parametrize("broken", ["USDC-GBP", "GBP_USD"])
def test_one_market_down_does_not_stop_the_other(engine: Engine, broken):
    for market in ("USDC-GBP", "GBP_USD"):
        add_alert(engine, market, Level("up", D("1")), T)
    sent: list[str] = []
    with pytest.raises(requests.ConnectionError):
        run_price_alerts(engine, sent.append, Prices([bar(1, 1.1)], {broken}), at(5))
    assert len(sent) == 1


def test_what_cannot_be_saved(engine: Engine):
    for market, rule in [
        ("BTC-GBP", Level("up", D("1"))),
        ("GBP_USD", Move("up", D("0.05"), 15)),
        ("GBP_USD", Move("up", D("0.5"), 17)),
    ]:
        with pytest.raises(ValueError):
            add_alert(engine, market, rule, T)
    for _ in range(MAX_ALERTS):
        last = add_alert(engine, "GBP_USD", Level("up", D("1.4")), T)
    with pytest.raises(ValueError, match="already waiting"):
        add_alert(engine, "GBP_USD", Level("up", D("1.4")), T)
    assert delete_alert(engine, last.id) and not delete_alert(engine, last.id)


# Coinbase


def test_coinbase_candles_are_low_before_high_and_newest_first():
    # [time, low, high, open, close, volume], as in Coinbase's documentation.
    payload = [
        [1798632060, D("0.7805"), D("0.7850"), D("0.7806"), D("0.7807"), D("120.5")],
        [1798632000, D("0.7801"), D("0.7806"), D("0.7802"), D("0.7805"), D("10")],
    ]
    first, second = parse_minutes(payload)
    assert first.ts == datetime(2026, 12, 30, 12, 0, tzinfo=UTC) and second.ts == at(1)
    assert (second.open, second.high, second.low, second.close) == (
        D("0.7806"), D("0.7850"), D("0.7805"), D("0.7807"),
    )  # fmt: skip


def test_coinbase_is_asked_for_utc_minutes_and_read_exactly():
    fetch = market_minutes(CoinbaseClient(session=requests.Session()), None)
    with responses.RequestsMock() as rsps:
        rsps.get(
            CANDLES,
            body="[[1798632060,0.7805,0.785,0.7806,0.7807,9],[1798631940,0.1,0.1,0.1,0.1,9]]",
            match=[
                responses.matchers.query_param_matcher(
                    {
                        "granularity": "60",
                        "start": "2026-12-30T12:00:00Z",
                        "end": "2026-12-30T12:05:00Z",
                    }
                )
            ],
        )
        (only,) = fetch("USDC-GBP", T, at(5))  # a candle from before the range is dropped
    assert only.high == D("0.785")
    with pytest.raises(RuntimeError, match="OANDA_API_TOKEN"):
        fetch("GBP_USD", T, at(5))


def test_gbp_usd_comes_from_oanda_with_the_unfinished_minute():
    payload = json.loads((FIXTURES / "oanda_candles_gbpusd_m1.json").read_text())
    payload["candles"][-1]["complete"] = False
    last = payload["candles"][-1]["mid"]
    fetch = market_minutes(CoinbaseClient(), OandaClient("https://oanda.example", "token"))
    with responses.RequestsMock() as rsps:
        rsps.get("https://oanda.example/v3/instruments/GBP_USD/candles", json=payload)
        bars = fetch("GBP_USD", T, at(5))
    assert len(bars) == len(payload["candles"])
    assert (bars[-1].high, bars[-1].low) == (D(last["h"]), D(last["l"]))


# The addresses


@pytest.fixture
def client(engine):
    app = create_app(engine)
    app.dependency_overrides[get_now] = lambda: T
    with TestClient(app) as c:
        yield c


def test_save_list_and_delete(client):
    level = client.post("/api/price-alerts", json={"direction": "up", "price": 0.784})
    assert level.status_code == 201
    assert level.json() | {"id": 0} == {
        "id": 0, "market": "USDC-GBP", "direction": "up", "price": 0.784, "percent": None,
        "minutes": None, "created_at": "2026-12-30T12:00:00Z", "done": False,
        "last_hit_at": None, "last_price": None, "last_sent_at": None,
    }  # fmt: skip
    move = {"market": "GBP_USD", "direction": "either", "percent": 0.5, "minutes": 60}
    assert client.post("/api/price-alerts", json=move).status_code == 201
    listed = client.get("/api/price-alerts").json()
    assert [a["percent"] for a in listed] == [0.5, None]
    path = f"/api/price-alerts/{level.json()['id']}"
    assert [client.delete(path).status_code for _ in range(2)] == [204, 404]


@pytest.mark.parametrize(
    "body",
    [
        {"direction": "either", "price": 1.3},
        {"direction": "up"},
        {"direction": "up", "percent": 0.5},
        {"direction": "up", "price": 1.3, "percent": 0.5, "minutes": 60},
        {"direction": "up", "price": -1},
        {"direction": "up", "percent": 0.5, "minutes": 7},
        {"direction": "up", "price": 1.3, "market": "BTC-GBP"},
    ],
)
def test_a_wrong_alert_is_refused(client, body):
    assert client.post("/api/price-alerts", json=body).status_code == 422
