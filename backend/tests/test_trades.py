"""Eddy's Coinbase record (spec section 39). Every trade here is made up."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, update

from fxlens.api.app import create_app, get_now
from fxlens.db.models import CoinbaseMove, EventOccurrence
from fxlens.domain.coinbase import (
    BUY,
    IN,
    OUT,
    SELL,
    Move,
    UnknownFile,
    near,
    parse_export,
    round_trips,
    tally,
)
from fxlens.seed import run_seed
from fxlens.sources.oanda import format_oanda_time
from fxlens.trades import add_market_rates, import_export

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
T = datetime(2026, 3, 11, 12, 20, tzinfo=UTC)
HEAD = (
    "ID,Timestamp,Transaction Type,Asset,Quantity Transacted,Price Currency,"
    "Price at Transaction,Subtotal,Total (inclusive of fees and/or spread),"
    "Fees and/or Spread,Notes\n"
)
HISTORY = (
    "\nTransactions\nUser,Sample Person,00000000-0000\n" + HEAD
    + 'a1,2026-03-11 12:20:00 UTC,Advanced Trade Buy,USDC,1250,GBP,£0.80,"£1,000.00",'
    '"£1,000.01",£0.01,"Bought 1,250 USDC for 1,000.01 GBP on USDC-GBP at 0.8 GBP/USDC"\n'
    'a2,2026-03-11 15:20:00 UTC,Advanced Trade Sell,USDC,-1250,GBP,£0.804,"-£1,005.00",'
    '"-£1,004.99",£0.01,"Sold 1,250 USDC for 1,004.99 GBP on USDC-GBP at 0.804 GBP/USDC"\n'
    "a3,2026-03-12 09:00:00 UTC,Advanced Trade Buy,BTC,0.01,GBP,£1,£1,£1,£0,"
    "Bought 0.01 BTC for 500.5 USDC on BTC-USDC at 50050 USDC/BTC\n"
    "a4,2026-03-12 10:00:00 UTC,Send,BTC,-0.01,GBP,£1,£1,£1,£0,Sent 0.01 BTC to someone\n"
    "a5,2026-03-13 10:00:00 UTC,Reward Income,USDC,0.5,GBP,£1,£1,£1,£0,\n"
    "a6,2026-03-14 10:00:00 UTC,Pro Deposit,USDC,-100,GBP,£1,£1,£1,£0,\n"
    "a7,2026-03-15 10:00:00 UTC,Something New,USDC,7,GBP,£1,£1,£1,£0,\n"
    "a8,2026-03-16 10:00:00 UTC,Convert,USDC,-40,GBP,£1,£1,£1,£0,"
    "Converted 40 USDC to 0.001 BTC\n"
)  # fmt: skip


def move(hours: float, kind: str, usdc, gbp=None, rate=None, fee=None) -> Move:
    return Move(
        f"{kind}{hours}", T + timedelta(hours=hours), kind, D(usdc),
        None if gbp is None else D(gbp), None if fee is None else D(fee),
        gbp_usd=None if rate is None else D(rate),
    )  # fmt: skip


def test_reads_a_transaction_history():
    parsed = parse_export(HISTORY)
    assert [(m.kind, m.usdc, m.gbp, m.fee) for m in parsed.moves] == [
        (BUY, D(1250), D("1000.01"), D("0.01")),
        (SELL, D(1250), D("1004.99"), D("0.01")),
        (OUT, D("500.5"), None, None),  # spent on another coin
        (IN, D("0.5"), None, None),
        (OUT, D(40), None, None),
    ]
    assert parsed.moves[0].at == T
    assert parsed.unread == {"Something New": 1}


def test_older_history_without_ids_keeps_equal_rows_apart():
    row = "2021-03-11T12:20:00Z,Buy,USDC,100,GBP,0.72,72,73,1,Bought 100 USDC for £73.00 GBP\n"
    text = (
        "Timestamp,Transaction Type,Asset,Quantity Transacted,Spot Price Currency,"
        "Spot Price at Transaction,Subtotal,Total (inclusive of fees and/or spread),"
        "Fees and/or Spread,Notes\n" + row * 2
    )
    moves = parse_export(text).moves
    assert [(m.kind, m.gbp, m.fee) for m in moves] == [(BUY, D(73), D(1))] * 2
    assert len({m.key for m in moves}) == 2
    assert [m.key for m in moves] == [m.key for m in parse_export(text).moves]


FILLS = (
    "portfolio,trade id,product,side,created at,size,size unit,price,fee,total,"
    "price/fee/total unit\n"
    "default,11,USDC-GBP,BUY,2022-03-11T12:20:00.123Z,100,USDC,0.75,0.10,-75.10,GBP\n"
    "default,12,USDC-GBP,SELL,2022-03-11T13:20:00.123Z,100,USDC,0.76,0.10,75.90,GBP\n"
    "default,12,BTC-USDC,BUY,2022-03-11T14:20:00.123Z,0.1,BTC,40000,4,-4004,USDC\n"
    "default,13,BTC-GBP,BUY,2022-03-11T14:20:00.123Z,0.1,BTC,40000,4,-4004,GBP\n"
)
ACCOUNT = (
    "portfolio,type,time,amount,balance,amount/balance unit,transfer id,trade id,order id\n"
    "default,deposit,2022-03-11T12:00:00.0Z,500,500,GBP,x,,\n"
    "default,match,2022-03-11T12:20:00.123Z,-75,425,GBP,,11,o1\n"
    "default,fee,2022-03-11T12:20:00.123Z,-0.10,424.9,GBP,,11,o1\n"
    "default,match,2022-03-11T12:20:00.123Z,100,100,USDC,,11,o1\n"
    "default,match,2022-03-11T13:20:00.123Z,76,1,GBP,,12,o2\n"
    "default,fee,2022-03-11T13:20:00.123Z,-0.10,1,GBP,,12,o2\n"
    "default,match,2022-03-11T13:20:00.123Z,-100,0,USDC,,12,o2\n"
    "default,match,2022-03-11T14:20:00.123Z,-4000,0,USDC,,12,o3\n"
    "default,fee,2022-03-11T14:20:00.123Z,-4,0,USDC,,12,o3\n"
    "default,match,2022-03-11T14:20:00.123Z,0.1,0.1,BTC,,12,o3\n"
)


def test_both_pro_reports_give_the_same_trades():
    fills, account = parse_export(FILLS).moves, parse_export(ACCOUNT).moves
    assert [(m.kind, m.usdc, m.gbp, m.fee) for m in fills] == [
        (BUY, D(100), D("75.10"), D("0.10")),
        (SELL, D(100), D("75.90"), D("0.10")),
        (OUT, D(4004), None, None),
    ]
    assert account == fills


def test_another_file_is_refused():
    with pytest.raises(UnknownFile):
        parse_export("Date,Amount\n2026-01-01,5\n")


def test_first_in_first_out_with_a_part_sale():
    record = round_trips(
        [
            move(0, BUY, 100, 80, fee="0.2"),
            move(24, BUY, 100, 70),
            move(48, SELL, 150, 120, fee="0.3"),
        ]
    )
    [trip] = record.trips
    assert (trip.usdc, trip.paid, trip.received, trip.profit) == (150, 115, 120, 5)
    assert trip.fees == D("0.5")
    assert trip.opened == T
    assert trip.held == timedelta(hours=40)  # 100 for 48 hours and 50 for 24
    assert (record.open_usdc, record.open_paid) == (50, 35)
    assert trip.from_pound is None


def test_an_order_filled_in_parts_is_one_sale():
    sold = [move(1, SELL, 40, 33), move(1.1, SELL, 60, 49), move(5, SELL, 100, 90)]
    record = round_trips([move(0, BUY, 200, 160), *sold])
    assert [(t.usdc, t.profit) for t in record.trips] == [(100, 2), (100, 10)]
    assert tally(record.trips).won == 2


def test_usdc_from_elsewhere_makes_no_trip():
    record = round_trips([move(0, IN, 60), move(1, BUY, 40, 32), move(2, SELL, 120, 96)])
    [trip] = record.trips
    assert (trip.usdc, trip.paid, trip.received) == (40, 32, 32)
    assert record.unmatched_usdc == 80  # 60 that came in and 20 never seen


def test_usdc_sent_away_is_not_sold_later():
    record = round_trips(
        [move(0, BUY, 100, 80), move(1, OUT, 100), move(2, BUY, 100, 70), move(3, SELL, 100, 71)]
    )
    assert [t.profit for t in record.trips] == [1]
    assert record.moved_out == 100


def test_splits_the_profit_between_the_pound_and_coinbase():
    # The pound falls from 1.25 to 1.24, and Coinbase pays 5 pounds more than that explains.
    fair = 1000 / D("1.24")
    record = round_trips(
        [move(0, BUY, 1000, 800, rate="1.25"), move(1, SELL, 1000, fair + 5, rate="1.24")]
    )
    [trip] = record.trips
    assert trip.from_pound == pytest.approx(fair - 800)
    assert trip.from_coinbase == pytest.approx(D(5))
    assert trip.swing is True
    assert trip.from_pound + trip.from_coinbase == trip.profit


def test_near_a_release():
    releases = [(T, "CPI"), (T, "Claims"), (T + timedelta(hours=5), "FOMC")]
    assert near(releases, T + timedelta(minutes=60)) == ["CPI", "Claims"]
    assert near(releases, T + timedelta(minutes=61)) == []


class FakeOanda:
    """One pip lower every minute from T. No prices at weekends."""

    def __init__(self):
        self.requests = []

    def fetch(self, req):
        self.requests.append(req)
        candles, t = [], req.start
        while t < req.end:
            if t.weekday() < 5:
                close = str(D("1.25") - D("0.0001") * int((t - T).total_seconds() // 60))
                px = dict.fromkeys("ohlc", close)
                candles.append({"complete": True, "volume": 1, "time": format_oanda_time(t),
                                "mid": px, "bid": px, "ask": px})  # fmt: skip
            t += timedelta(minutes=1)
        return {"candles": candles}


def test_import_twice_and_market_rates(engine):
    first = import_export(engine, HISTORY, NOW)
    assert (first.added, first.known) == (5, 0)
    again = import_export(engine, HISTORY, NOW)
    assert (again.added, again.known) == (0, 5)

    oanda = FakeOanda()
    assert add_market_rates(engine, oanda, NOW) == (2, 0)
    assert len(oanda.requests) == 1  # three hours apart: one request
    assert add_market_rates(engine, oanda, NOW) == (0, 0)
    with engine.connect() as conn:
        rates = conn.execute(
            select(CoinbaseMove.kind, CoinbaseMove.gbp_usd)
            .where(CoinbaseMove.gbp_usd.is_not(None))
            .order_by(CoinbaseMove.at_utc)
        ).all()
    # The candle before each trade: one minute before T, and 179 minutes after it.
    assert rates == [(BUY, D("1.2501")), (SELL, D("1.2321"))]


def test_a_weekend_trade_is_looked_up_once_and_stays_empty(engine):
    saturday = HISTORY.replace("2026-03-11", "2026-03-14")
    import_export(engine, saturday, NOW)
    oanda = FakeOanda()
    assert add_market_rates(engine, oanda, NOW) == (2, 0)
    assert add_market_rates(engine, oanda, NOW) == (0, 0)
    with engine.connect() as conn:
        assert conn.scalar(select(func.count(CoinbaseMove.gbp_usd))) == 0


def test_the_same_trade_in_two_kinds_of_report_is_stored_once(engine):
    import_export(engine, FILLS, NOW)
    text = HEAD + (
        "z9,2022-03-11 12:20:00 UTC,Advanced Trade Buy,USDC,100,GBP,£0.75,£75,£75.10,£0.10,"
        "Bought 100 USDC for 75.10 GBP on USDC-GBP at 0.75 GBP/USDC\n"
    )
    assert import_export(engine, text, NOW).added == 0


@pytest.fixture
def client(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    app = create_app(engine)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as c:
        yield c


def test_api_from_empty_to_a_record_and_back(client, engine):
    empty = client.get("/api/trades").json()
    assert (empty["total"], empty["trips"], empty["imported_at"]) == (None, [], None)

    done = client.post("/api/trades/import", json={"text": HISTORY}).json()
    assert done == {"added": 5, "known": 0, "unread": {"Something New": 1}}
    with engine.begin() as conn:
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_CPI", release_at_utc=T + timedelta(minutes=10), source="made up",
                fetched_at=NOW,
            )
        )  # fmt: skip
        conn.execute(update(CoinbaseMove).values(gbp_usd=D("1.25"), priced_at=NOW))

    d = client.get("/api/trades").json()
    assert d["total"]["profit"] == pytest.approx(4.98)
    [trip] = d["trips"]
    assert trip["from_pound"] == pytest.approx(0)
    assert trip["held_hours"] == 3
    assert trip["bought_near"] == ["CPI (headline and core)"]
    assert trip["sold_near"] == []
    assert [(g["name"], g["trips"]) for g in d["groups"]] == [
        ("Better than the market", 1),
        ("Within an hour of a release", 1),
        ("2026", 1),
    ]
    assert d["waiting"] == 0

    assert client.delete("/api/trades").status_code == 204
    assert client.get("/api/trades").json()["trips"] == []


def test_api_refuses_another_file(client):
    r = client.post("/api/trades/import", json={"text": "Date,Amount\n"})
    assert r.status_code == 422
    assert "not a Coinbase" in r.json()["detail"]
