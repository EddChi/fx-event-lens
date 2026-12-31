"""API tests against a seeded test database. No network."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from fxlens.api.app import create_app, get_now
from fxlens.compute_reactions import compute_reactions
from fxlens.db.models import CalendarSnapshot, Candle, EventOccurrence, NewsItem, PaperTrade
from fxlens.db.runs import record_run
from fxlens.seed import run_seed

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
CPI_T = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)


@pytest.fixture
def client(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    feed = json.loads((FIXTURES / "ff_calendar_thisweek.json").read_text())
    with engine.begin() as conn:
        conn.execute(insert(CalendarSnapshot).values(fetched_at=NOW, raw_json=feed))
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_CPI",
                release_at_utc=CPI_T,
                actual=D("0.27"),  # FRED index levels; BLS publishes 0.3
                forecast=D("0.2"),
                previous=D("0.20"),
                unit="% m/m",
                source="fred",
                fetched_at=NOW,
            )
        )
        rows = []
        for i in range(-31, 121):
            ts = CPI_T + timedelta(minutes=i)
            c = D("1.30000") - D("0.00010") * max(i, 0)
            rows.append(
                dict(
                    instrument="GBP_USD", granularity="M1", ts_utc=ts, o=c, h=c, l=c, c=c,
                    bid_c=c, ask_c=c + D("0.00010"), volume=5, complete=True, source="oanda",
                )
            )  # fmt: skip
        conn.execute(insert(Candle), rows)
        conn.execute(
            insert(NewsItem),
            [
                dict(id="1", published_at_utc=NOW - timedelta(hours=1),
                     headline="Sterling slips before Bank of England", summary=None,
                     source="Wire", url=None, category="forex", fetched_at=NOW),
                dict(id="2", published_at_utc=NOW - timedelta(hours=2),
                     headline="Dollar firm as Fed speakers line up", summary="",
                     source="Wire", url=None, category="general", fetched_at=NOW),
                dict(id="3", published_at_utc=NOW - timedelta(hours=3),
                     headline="Oil steady", summary="Brent near 70 for us all",
                     source="Wire", url=None, category="general", fetched_at=NOW),
                dict(id="4", published_at_utc=NOW - timedelta(hours=30),
                     headline="Pound rallies", summary=None,
                     source="Wire", url=None, category="forex", fetched_at=NOW),
            ],
        )  # fmt: skip
    compute_reactions(engine, "US_CPI", "GBP_USD", now=NOW)
    record_run(engine, "ingest news", "first", NOW - timedelta(hours=2))
    record_run(engine, "ingest news", "second", NOW - timedelta(hours=1))
    record_run(engine, "seed", "10 definitions", NOW - timedelta(hours=3))

    app = create_app(engine)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as c:
        yield c


def occurrence_id(engine, code, t):
    with engine.connect() as conn:
        return conn.scalar(
            select(EventOccurrence.id).where(
                EventOccurrence.event_code == code, EventOccurrence.release_at_utc == t
            )
        )


def test_upcoming_this_week(client, engine):
    r = client.get("/api/events/upcoming")
    assert r.status_code == 200
    rows = r.json()
    titles = [(x["currency"], x["title"]) for x in rows]
    assert titles == [
        ("GBP", "Claimant Count Change"),
        ("GBP", "CPI m/m"),
        ("USD", "Federal Funds Rate"),
        ("GBP", "Official Bank Rate"),
    ]  # medium impact and EUR rows left out, sorted by time
    claimant, ukcpi, fed, boe = rows
    assert claimant["release_at_utc"] == "2026-12-15T07:00:00Z"
    assert claimant["event_code"] == "UK_LABOUR" and claimant["occurrence_id"] is None
    assert ukcpi["event_code"] is None  # title not tracked
    assert fed["forecast"] == "3.50%" and fed["event_code"] == "US_FOMC"
    boe_t = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert boe["occurrence_id"] == occurrence_id(engine, "UK_BOE", boe_t)
    assert all(x["source"] == "forexfactory" for x in rows)  # seeded BoE row not repeated


def test_upcoming_adds_seeded_dates_beyond_the_snapshot(client):
    rows = client.get("/api/events/upcoming", params={"days": 60, "ccy": "USD"}).json()
    seeded = [x for x in rows if x["source"] == "seed"]
    assert [(x["event_code"], x["release_at_utc"]) for x in seeded] == [
        ("US_FOMC_MIN", "2026-12-30T19:00:00Z"),
        ("US_ISM_MFG", "2027-01-05T15:00:00Z"),
        ("US_ISM_SVC", "2027-01-07T15:00:00Z"),
        ("US_FOMC", "2027-01-27T19:00:00Z"),
        ("US_ISM_MFG", "2027-02-01T15:00:00Z"),
        ("US_ISM_SVC", "2027-02-03T15:00:00Z"),
    ]
    assert all(x["currency"] == "USD" for x in rows)


def test_upcoming_filters(client):
    rows = client.get("/api/events/upcoming", params={"impact": "medium"}).json()
    assert [x["title"] for x in rows] == ["Unemployment Claims"]
    assert client.get("/api/events/upcoming", params={"days": 0}).status_code == 422


def test_history_with_metrics(client):
    r = client.get("/api/events/US_CPI/history", params={"limit": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == "US_CPI" and body["release_tz"] == "America/New_York"
    assert len(body["releases"]) == 1
    rel = body["releases"][0]
    assert rel["release_at_utc"] == "2026-12-10T13:30:00Z"
    assert (rel["actual"], rel["previous"], rel["unit"]) == (0.27, 0.2, "% m/m")
    assert (rel["actual_published"], rel["forecast"], rel["surprise"]) == (0.3, 0.2, 0.1)
    m = rel["metrics"]
    assert (m["pips_t1"], m["pips_t5"], m["pips_t60"]) == (0.0, -4.0, -59.0)
    assert (m["max_up_60"], m["max_down_60"], m["range_60"]) == (0.0, -59.0, 59.0)


def test_history_without_metrics_and_unknown_code(client):
    body = client.get("/api/events/US_FOMC/history").json()
    assert len(body["releases"]) == 8
    assert body["releases"][0]["release_at_utc"] == "2026-12-09T19:00:00Z"  # newest first
    assert all(r["metrics"] is None for r in body["releases"])
    assert client.get("/api/events/NOPE/history").status_code == 404


def test_window(client, engine):
    occ = occurrence_id(engine, "US_CPI", CPI_T)
    body = client.get(f"/api/occurrences/{occ}/window").json()
    assert body["release_at_utc"] == "2026-12-10T13:30:00Z"
    candles = body["candles"]
    assert len(candles) == 150  # 13:00 to 15:29
    assert candles[0]["ts_utc"] == "2026-12-10T13:00:00Z"
    assert candles[-1]["ts_utc"] == "2026-12-10T15:29:00Z"
    assert candles[31]["c"] == pytest.approx(1.2999)
    short = client.get(f"/api/occurrences/{occ}/window", params={"before": 1, "after": 2})
    assert [c["ts_utc"][11:16] for c in short.json()["candles"]] == ["13:29", "13:30", "13:31"]
    assert client.get(f"/api/occurrences/{occ}/window", params={"gran": "H1"}).status_code == 422
    assert client.get("/api/occurrences/999999/window").status_code == 404


def test_pair_parameter(client, engine):
    # Only GBP/USD candles are stored in the fixture, so EUR/USD comes back empty.
    occ = occurrence_id(engine, "US_CPI", CPI_T)
    eur = client.get(f"/api/occurrences/{occ}/window", params={"pair": "eur_usd"}).json()
    assert eur["instrument"] == "EUR_USD" and eur["candles"] == []
    gbp = client.get(f"/api/occurrences/{occ}/window").json()
    assert gbp["instrument"] == "GBP_USD" and len(gbp["candles"]) == 150
    hist = client.get("/api/events/US_CPI/history", params={"pair": "EUR_USD"}).json()
    assert hist["releases"][0]["metrics"] is None
    assert client.get("/api/events/US_CPI/history", params={"pair": "USD_JPY"}).status_code == 422
    bad = client.get(f"/api/occurrences/{occ}/window", params={"pair": "USD_JPY"})
    assert bad.status_code == 422


def test_news(client):
    all_news = client.get("/api/news").json()
    assert [n["id"] for n in all_news] == ["1", "2", "3"]  # last 24 hours, newest first
    assert [n["id"] for n in client.get("/api/news", params={"ccy": "GBP"}).json()] == ["1"]
    assert [n["id"] for n in client.get("/api/news", params={"ccy": "USD"}).json()] == ["2"]
    week = client.get("/api/news", params={"ccy": "GBP", "hours": 48}).json()
    assert [n["id"] for n in week] == ["1", "4"]
    assert [n["region"] for n in all_news] == ["UK", "US", None]
    assert all(n["sentiment"] is None and n["sentiment_score"] is None for n in all_news)


def test_news_sentiment(client, engine):
    from fxlens.sentiment import compute_sentiment

    labels = {"Sterling slips before Bank of England": ("negative", 0.91)}
    compute_sentiment(engine, lambda texts: [labels.get(t, ("neutral", 0.6)) for t in texts], NOW)
    first = client.get("/api/news").json()[0]
    assert (first["sentiment"], first["sentiment_score"]) == ("negative", 0.91)


def test_health(client):
    body = client.get("/api/health").json()
    assert body["database"] == "ok"
    runs = {r["command"]: r for r in body["last_runs"]}
    assert set(runs) == {"ingest news", "seed"}
    assert runs["ingest news"]["summary"] == "second"
    assert runs["ingest news"]["finished_at"] == "2026-12-14T11:00:00Z"


def test_openapi_docs(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {
        "/api/events",
        "/api/events/upcoming",
        "/api/events/{code}/history",
        "/api/events/{code}/paths",
        "/api/events/{code}/spread",
        "/api/events/{code}/surprises",
        "/api/events/{code}/expect",
        "/api/occurrences/{occurrence_id}/window",
        "/api/news",
        "/api/backtest",
        "/api/backtest/grid",
        "/api/paper",
        "/api/paper/rules",
        "/api/paper/rules/{rule_id}",
        "/api/paper/rules/{rule_id}/stop",
        "/api/outlook",
        "/api/paper/spikes",
        "/api/price-alerts",
        "/api/price-alerts/{alert_id}",
        "/api/trades",
        "/api/trades/import",
        "/api/health",
    }


def test_backtest(client):
    # Candles fall 1 pip a minute from T, bid = mid, ask = mid + 1 pip. At T+6 the mid is
    # 5 pips down (candle stamped T+5), so follow goes short at the bid 1.29950 and buys back
    # at T+60 at the ask 1.29420 (candle stamped T+59: mid 1.29410).
    r = client.get("/api/backtest?event=us_cpi&entry=6&exit=60&mode=follow")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pair"] == "GBP_USD" and body["event"] == "US_CPI"
    assert body["rule"] == {"entry": 6, "exit": 60, "mode": "follow", "min_move": 5.0}
    [trade] = body["trades"]
    assert trade["side"] == "short"
    assert (trade["signal"], trade["entry_price"], trade["exit_price"]) == (-5.0, 1.2995, 1.2942)
    assert (trade["gross"], trade["net"]) == (54.0, 53.0)
    assert body["summary"]["trades"] == 1 and body["summary"]["t_score"] is None
    codes = {e["code"] for e in body["events"]}
    assert "US_CPI" in codes and all(e["currency"] in ("USD", "GBP") for e in body["events"])


def test_backtest_skips_small_moves_and_checks_input(client):
    body = client.get("/api/backtest?event=US_CPI&entry=2&exit=60").json()
    assert body["trades"][0]["side"] is None
    assert body["trades"][0]["skipped"] == "move under 5 pips at entry"
    assert client.get("/api/backtest?entry=60&exit=60").status_code == 422
    assert client.get("/api/backtest?mode=up").status_code == 422
    assert client.get("/api/backtest?pair=USD_JPY").status_code == 422
    assert client.get("/api/backtest?event=NOPE").status_code == 404


def test_spread(client):
    body = client.get("/api/events/US_CPI/spread").json()
    # The fixture's candles all have a 1 pip spread.
    assert (body["releases"], body["normal"], body["peak"], body["back_to_normal"]) == (
        1, 1.0, 1.0, 1.0,
    )  # fmt: skip
    assert body["not_back"] == 0
    assert [m["minute"] for m in body["minutes"]][:2] == [-10, -9]
    (r,) = body["by_release"]
    assert r["release_at_utc"] == "2026-12-10T13:30:00Z"
    assert (r["at_release"], r["at_1"], r["peak_minute"], r["back_to_normal"]) == (1.0, 1.0, 1, 1)
    # Outside the pair's currencies: nothing, not an error.
    assert (
        client.get("/api/events/UK_BOE/spread", params={"pair": "EUR_USD"}).json()["by_release"]
        == []
    )
    assert client.get("/api/events/NOPE/spread").status_code == 404


def test_paths(client):
    body = client.get("/api/events/US_CPI/paths").json()
    assert (body["pair"], body["first_minute"]) == ("GBP_USD", -10)
    (r,) = body["releases"]
    assert r["release_at_utc"] == "2026-12-10T13:30:00Z"
    assert len(r["moves"]) == 71
    assert r["moves"][:11] == [0.0] * 11  # flat up to the release
    # The same figures as the reaction metrics at 1, 5, 15 and 60 minutes.
    m = client.get("/api/events/US_CPI/history").json()["releases"][0]["metrics"]
    assert [r["moves"][10 + n] for n in (1, 5, 15, 60)] == [
        m["pips_t1"], m["pips_t5"], m["pips_t15"], m["pips_t60"],
    ]  # fmt: skip
    # Outside the pair's currencies: nothing, not an error.
    assert (
        client.get("/api/events/UK_BOE/paths", params={"pair": "EUR_USD"}).json()["releases"] == []
    )
    assert client.get("/api/events/NOPE/paths").status_code == 404
    assert client.get("/api/events/US_CPI/paths?limit=25").status_code == 422


def test_events_list(client):
    body = client.get("/api/events").json()
    cpi = next(e for e in body if e["code"] == "US_CPI")
    # one past release; candles fall 1 pip a minute, so 59 pips after 60 min and in range
    assert (cpi["releases"], cpi["reactions"]) == (1, 1)
    assert cpi["last_release_at_utc"] == "2026-12-10T13:30:00Z"
    assert (cpi["median_size_t60"], cpi["median_range_60"]) == (59.0, 59.0)
    assert {e["currency"] for e in body} == {"USD", "GBP"}
    assert [e["currency"] for e in body] == sorted((e["currency"] for e in body), reverse=True)
    eur = client.get("/api/events?pair=EUR_USD").json()
    assert {e["currency"] for e in eur} <= {"USD", "EUR"}
    assert client.get("/api/events?pair=USD_JPY").status_code == 422


def test_paper_rules(client, engine):
    assert client.get("/api/paper").json() == []
    body = {"event": "us_cpi", "pair": "GBP_USD", "mode": "fade", "entry": 1, "exit": 60}
    r = client.post("/api/paper/rules", json=body)
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["created"] is True
    rule = saved["rule"]
    assert rule["event_code"] == "US_CPI" and rule["pair"] == "GBP_USD"
    assert rule["rule"] == {"entry": 1, "exit": 60, "mode": "fade", "min_move": 5.0}
    assert rule["description"].startswith("CPI (headline and core): fade the move at T+1")
    assert rule["created_at"] == "2026-12-14T12:00:00Z" and rule["stopped_at"] is None
    assert rule["trades"] == [] and rule["summary"]["trades"] == 0

    again = client.post("/api/paper/rules", json=body)
    assert again.status_code == 200 and again.json()["created"] is False
    assert again.json()["rule"]["id"] == rule["id"]

    # A stored result shows up with the rule's record.
    with engine.begin() as conn:
        conn.execute(
            insert(PaperTrade).values(
                rule_id=rule["id"], release_at_utc=NOW + timedelta(days=1), side="short",
                signal=D("8.0"), entry_price=D("1.30000"), exit_price=D("1.29900"),
                gross=D("11.0"), net=D("10.0"), skipped=None, recorded_at=NOW,
                message_sent_at=NOW,
            )
        )  # fmt: skip
    listed = client.get("/api/paper").json()
    assert [x["id"] for x in listed] == [rule["id"]]
    assert listed[0]["summary"]["trades"] == 1 and listed[0]["summary"]["total_net"] == 10.0
    assert listed[0]["trades"][0]["net"] == 10.0
    assert listed[0]["trades"][0]["release_at_utc"] == "2026-12-15T12:00:00Z"

    stopped = client.post(f"/api/paper/rules/{rule['id']}/stop")
    assert stopped.status_code == 200 and stopped.json()["stopped_at"] == "2026-12-14T12:00:00Z"
    assert client.post("/api/paper/rules/999/stop").status_code == 404

    assert client.delete(f"/api/paper/rules/{rule['id']}").status_code == 204
    assert client.get("/api/paper").json() == []
    assert client.delete(f"/api/paper/rules/{rule['id']}").status_code == 404
    running = client.post("/api/paper/rules", json=body).json()["rule"]
    r = client.delete(f"/api/paper/rules/{running['id']}")
    assert r.status_code == 409 and "stop it first" in r.text


def test_backtest_buy_usd_before_the_release(client):
    # Flat at 1.30000 before T, so buying USD at T-5 sells GBP/USD at the bid 1.30000.
    r = client.get("/api/backtest?event=US_CPI&entry=-5&exit=60&mode=buy_usd&min_move=10")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rule"] == {"entry": -5, "exit": 60, "mode": "buy_usd", "min_move": 0.0}
    trade = body["trades"][0]
    assert trade["side"] == "short" and trade["signal"] is None
    assert trade["entry_price"] == 1.3
    assert client.get("/api/backtest?entry=-5&mode=follow").status_code == 422
    assert client.get("/api/backtest?entry=-21&mode=buy_usd").status_code == 422


def test_backtest_grid(client):
    r = client.get(
        "/api/backtest/grid?event=US_CPI&mode=follow&entry=6&entry=1&exit=60&exit=5&exit=60"
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["entries"], body["exits"]) == ([1, 6], [5, 60])
    cells = {(c["entry"], c["exit"]): c["summary"] for c in body["cells"]}
    assert list(cells) == [(1, 5), (1, 60), (6, 5), (6, 60)]
    assert cells[(6, 5)] is None  # entry not before exit
    # The same numbers as the single backtest of that cell.
    single = client.get("/api/backtest?event=US_CPI&entry=6&exit=60&mode=follow").json()
    assert cells[(6, 60)] == single["summary"]
    assert cells[(1, 60)]["trades"] == 0  # a 1 pip move is under the 5 pip minimum

    fixed = client.get("/api/backtest/grid?mode=buy_usd&min_move=10&entry=-5&exit=60").json()
    assert fixed["min_move"] == 0.0 and fixed["event"] is None
    assert fixed["cells"][0]["summary"]["trades"] >= 1
    assert client.get("/api/backtest/grid?entry=1").status_code == 422  # no exit
    many = "&".join(f"entry={m}" for m in range(1, 14))
    assert client.get(f"/api/backtest/grid?{many}&exit=60").status_code == 422
    assert client.get("/api/backtest/grid?entry=1&exit=60&event=NOPE").status_code == 404


def test_paper_rules_rejects_bad_input(client):
    def post(**changes):
        body = {"event": "US_CPI", "pair": "GBP_USD", "mode": "follow", "entry": 1, "exit": 60}
        return client.post("/api/paper/rules", json=body | changes)

    assert post(event="NOPE").status_code == 422
    assert "does not move EUR_USD" in post(event="UK_CPI", pair="EUR_USD").text
    assert post(pair="USD_JPY").status_code == 422
    assert post(mode="both").status_code == 422
    assert post(entry=60, exit=30).status_code == 422
    assert post(exit=500).status_code == 422
    assert post(entry=-1, mode="fade").status_code == 422
    ok = post(entry=-1, mode="buy_usd", min_move=7)
    assert ok.status_code == 201 and ok.json()["rule"]["rule"]["min_move"] == 0.0
    # A web page can send a form or text/plain post without the browser asking first, so
    # only a JSON body is accepted.
    raw = json.dumps({"event": "US_CPI"})
    for kind in ("application/x-www-form-urlencoded", "text/plain"):
        r = client.post("/api/paper/rules", content=raw, headers={"content-type": kind})
        assert r.status_code == 422, kind
