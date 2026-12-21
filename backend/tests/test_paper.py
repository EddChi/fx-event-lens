"""Paper trading: saving rules, finding due releases, recording and announcing results."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
import responses
from sqlalchemy import insert, select

from fxlens.db.models import CalendarSnapshot, EventOccurrence, PaperTrade
from fxlens.domain.backtest import Quote, Rule
from fxlens.paper import (
    LATE,
    NotStopped,
    add_rule,
    delete_rule,
    describe,
    due_releases,
    export_rules,
    get_rule,
    import_rules,
    list_rules,
    oanda_quotes,
    run_paper,
    stop_rule,
    stored_quotes,
)
from fxlens.seed import run_seed
from fxlens.sources.oanda import OandaClient

T = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)  # US CPI
SAVED = T - timedelta(days=1)
NOW = T + timedelta(minutes=62)
BASE = D("1.30000")
PIP = D("0.0001")
FOLLOW_6_60 = Rule(entry=6, exit=60, mode="follow", min_move=D(5))


def quotes(pair: str, start: datetime, end: datetime) -> list[Quote]:
    """Flat at 1.30000 before T, then 1 pip lower every minute: the candle stamped T+m
    closes at 1.30000 - (m + 1) pips. Bid = mid, ask = mid + 1 pip."""
    out = []
    t = start
    while t < end:
        m = int((t - T).total_seconds() // 60)
        mid = BASE if m < 0 else BASE - (m + 1) * PIP
        out.append(Quote(t, mid, mid, mid + PIP))
        t += timedelta(minutes=1)
    return out


@pytest.fixture
def engine_factory(tmp_path, seeds_dir):
    """A second, separate database (another machine). SQLite, as only the copy matters."""
    from sqlalchemy import create_engine

    from fxlens.db.models import Base

    made = []

    def make():
        eng = create_engine(f"sqlite:///{tmp_path / f'other{len(made)}.db'}")
        Base.metadata.create_all(eng)
        run_seed(eng, seeds_dir)
        made.append(eng)
        return eng

    yield make
    for eng in made:
        eng.dispose()


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        conn.execute(
            insert(EventOccurrence).values(
                event_code="US_CPI", release_at_utc=T, source="test", fetched_at=T
            )
        )
    return engine


def test_add_rule_saves_once_and_checks_the_event(db):
    saved, created = add_rule(db, "us_cpi", "gbp_usd", FOLLOW_6_60, SAVED)
    assert created and saved.event_code == "US_CPI" and saved.pair == "GBP_USD"
    assert saved.created_at == SAVED and saved.stopped_at is None
    again, created = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, NOW)
    assert not created and again.id == saved.id
    other, created = add_rule(db, "US_CPI", "GBP_USD", Rule(6, 30, "follow", D(5)), NOW)
    assert created and other.id != saved.id
    with pytest.raises(ValueError, match="Unknown event"):
        add_rule(db, "NOPE", "GBP_USD", FOLLOW_6_60, NOW)
    with pytest.raises(ValueError, match="does not move EUR_USD"):
        add_rule(db, "UK_CPI", "EUR_USD", FOLLOW_6_60, NOW)
    with pytest.raises(ValueError, match="Unknown pair"):
        add_rule(db, "US_CPI", "USD_JPY", FOLLOW_6_60, NOW)


def test_stopped_rule_can_be_saved_again(db):
    first, _ = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    stopped = stop_rule(db, first.id, SAVED + timedelta(hours=1))
    assert stopped is not None and stopped.stopped_at == SAVED + timedelta(hours=1)
    second, created = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED + timedelta(hours=2))
    assert created and second.id != first.id
    assert stop_rule(db, 999, NOW) is None


def test_delete_needs_a_stopped_rule_and_removes_its_trades(db):
    saved, _ = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    run_paper(db, lambda text: None, quotes, NOW)
    with pytest.raises(NotStopped):
        delete_rule(db, saved.id)
    stop_rule(db, saved.id, NOW)
    deleted = delete_rule(db, saved.id)
    assert deleted is not None and deleted.id == saved.id
    with db.connect() as conn:
        assert get_rule(conn, saved.id) is None
        assert conn.execute(select(*PaperTrade.__table__.c)).first() is None
    assert delete_rule(db, saved.id) is None


def test_due_releases_only_after_saving_and_after_the_exit(db):
    saved, _ = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    with db.connect() as conn:
        assert due_releases(conn, saved, T + timedelta(minutes=61)) == []  # exit + 2 min
        assert due_releases(conn, saved, NOW) == [T]
    late, _ = add_rule(
        db, "US_CPI", "GBP_USD", Rule(6, 30, "follow", D(5)), T + timedelta(minutes=1)
    )
    with db.connect() as conn:
        assert due_releases(conn, late, NOW) == []  # saved after the release


def test_due_releases_from_the_calendar_snapshot(db):
    """A release not stored yet is found in the Forex Factory snapshot."""
    nfp = datetime(2026, 12, 11, 13, 30, tzinfo=UTC)
    feed = [
        {"title": "Non-Farm Employment Change", "country": "USD",
         "date": "2026-12-11T08:30:00-05:00", "impact": "High", "forecast": "50K",
         "previous": "40K"},
    ]  # fmt: skip
    with db.begin() as conn:
        conn.execute(insert(CalendarSnapshot).values(fetched_at=SAVED, raw_json=feed))
    saved, _ = add_rule(db, "US_NFP", "GBP_USD", FOLLOW_6_60, SAVED)
    with db.connect() as conn:
        assert due_releases(conn, saved, nfp + timedelta(minutes=62)) == [nfp]


def test_run_paper_records_and_sends_once(db):
    saved, _ = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    sent: list[str] = []
    texts = run_paper(db, sent.append, quotes, NOW)
    assert texts == sent and len(sent) == 1
    # At T+6 the mid (candle T+5) is 6 pips down, so follow sells at the bid 1.29940. At
    # T+60 (candle T+59) the mid is 1.29400 and the ask 1.29410: 53.0 after the spread.
    text = sent[0]
    assert text.startswith("Paper trading: CPI (headline and core), 13:30 UK time, Thu 10 Dec")
    assert (
        "CPI (headline and core): follow the move at T+6 (5 pips or more), exit at T+60, GBP/USD"
        in text
    )
    assert "GBP/USD moved -6.0 pips by T+6." in text
    assert "Sold GBP/USD at 1.29940 (bid) at T+6, bought back at 1.29410 (ask) at T+60." in text
    assert "Result +53.0 pips after the spread (+54.0 before)." in text
    assert "Record since 9 Dec: 1 trade from 1 release, 1 won, net +53.0 pips." in text
    with db.connect() as conn:
        row = conn.execute(select(*PaperTrade.__table__.c)).one()
    assert row.rule_id == saved.id and row.side == "short" and row.net == D("53.0")
    assert row.message_sent_at is not None
    assert run_paper(db, sent.append, quotes, NOW + timedelta(minutes=5)) == []
    assert len(sent) == 1


def test_run_paper_no_trade_is_recorded_too(db):
    add_rule(db, "US_CPI", "GBP_USD", Rule(1, 60, "fade", D(5)), SAVED)
    sent: list[str] = []
    run_paper(db, sent.append, quotes, NOW)
    assert "No trade: move under 5 pips at entry (-1.0 at T+1)." in sent[0]
    assert "Record since 9 Dec: no trades yet from 1 release." in sent[0]
    with db.connect() as conn:
        row = conn.execute(select(*PaperTrade.__table__.c)).one()
    assert row.side is None and row.skipped == "move under 5 pips at entry"


def test_dry_run_records_nothing(db):
    add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    assert len(run_paper(db, lambda text: None, quotes, NOW, dry_run=True)) == 1
    with db.connect() as conn:
        assert conn.execute(select(*PaperTrade.__table__.c)).first() is None


def test_waits_for_prices_then_gives_up_announcing_when_late(db):
    add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    sent: list[str] = []
    assert run_paper(db, sent.append, lambda *a: [], NOW) == []  # no candles yet

    def short(pair, start, end):  # the exit candle is not complete yet
        return quotes(pair, start, end - timedelta(minutes=2))

    assert run_paper(db, sent.append, short, NOW) == []
    late = T + timedelta(minutes=60) + LATE + timedelta(minutes=1)
    assert len(run_paper(db, sent.append, quotes, late)) == 1
    assert sent == []  # recorded but not announced
    with db.connect() as conn:
        row = conn.execute(select(*PaperTrade.__table__.c)).one()
    assert row.net == D("53.0") and row.message_sent_at is None


def test_two_rules_on_one_release_share_a_message(db):
    add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    add_rule(db, "US_CPI", "GBP_USD", Rule(6, 60, "fade", D(5)), SAVED)
    sent: list[str] = []
    run_paper(db, sent.append, quotes, NOW)
    assert len(sent) == 1
    assert "+53.0 pips after the spread" in sent[0]
    assert "Bought GBP/USD at 1.29950 (ask) at T+6, sold at 1.29400 (bid) at T+60." in sent[0]
    assert "Result -55.0 pips after the spread (-54.0 before)." in sent[0]


def test_buy_usd_rule_enters_before_the_release(db):
    """The test candles are flat before T, so buying USD (selling GBP/USD) at T-1 gets the
    bid 1.30000 and buys back at T+60 at the ask 1.29410: 59.0 after the spread."""
    saved, _ = add_rule(db, "US_CPI", "GBP_USD", Rule(-1, 60, "buy_usd"), SAVED)
    assert describe(saved) == "CPI (headline and core): buy USD at T-1, exit at T+60, GBP/USD"
    sent: list[str] = []
    run_paper(db, sent.append, quotes, NOW)
    assert "Sold GBP/USD at 1.30000 (bid) at T-1, bought back at 1.29410 (ask) at T+60." in sent[0]
    assert "moved" not in sent[0]
    assert "Result +59.0 pips after the spread (+60.0 before)." in sent[0]


def test_quiet_pass_records_old_results_without_sending(db):
    add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    assert run_paper(db, None, quotes, NOW, min_age=LATE) == []  # too new: the alerts job's
    later = T + timedelta(minutes=60) + LATE
    assert len(run_paper(db, None, quotes, later, min_age=LATE)) == 1
    with db.connect() as conn:
        row = conn.execute(select(*PaperTrade.__table__.c)).one()
    assert row.net == D("53.0") and row.message_sent_at is None


def test_export_then_import_gives_the_same_rules(db, engine_factory):
    first, _ = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    second, _ = add_rule(db, "US_CPI", "EUR_USD", Rule(-1, 60, "buy_usd"), SAVED)
    stop_rule(db, second.id, NOW)
    with db.connect() as conn:
        data = export_rules(conn, NOW)
    assert data["rules"][0]["created_at"] == "2026-12-09T13:30:00Z"
    assert data["rules"][1]["stopped_at"] == "2026-12-10T14:32:00Z"
    data = json.loads(json.dumps(data))  # through a file and back

    other = engine_factory()
    r = import_rules(other, data)
    assert (r.added, r.stopped, r.unchanged, r.problems) == (2, 0, 0, [])
    with other.connect() as conn:
        rules = list_rules(conn)
    assert [(x.event_code, x.pair, x.rule.mode, x.created_at, x.stopped_at) for x in rules] == [
        ("US_CPI", "GBP_USD", "follow", SAVED, None),
        ("US_CPI", "EUR_USD", "buy_usd", SAVED, NOW),
    ]
    again = import_rules(other, data)
    assert (again.added, again.unchanged) == (0, 2)

    # Stopped on the first machine later: the import stops it here too.
    stop_rule(db, first.id, NOW + timedelta(days=1))
    with db.connect() as conn:
        data = json.loads(json.dumps(export_rules(conn, NOW)))
    assert import_rules(other, data).stopped == 1

    # Both machines then record the same trade for the same release.
    run_paper(db, None, quotes, NOW + LATE * 2, min_age=LATE)
    run_paper(other, None, quotes, NOW + LATE * 2, min_age=LATE)
    query = select(PaperTrade.release_at_utc, PaperTrade.side, PaperTrade.net)
    with db.connect() as a, other.connect() as b:
        assert a.execute(query).all() == b.execute(query).all()


def test_import_reports_bad_rules(db):
    data = {"version": 1, "rules": [
        {"event": "NOPE", "pair": "GBP_USD", "mode": "follow", "entry": 1, "exit": 60,
         "min_move": 5, "created_at": "2026-12-09T13:30:00Z", "stopped_at": None},
        {"event": "UK_CPI", "pair": "EUR_USD", "mode": "follow", "entry": 1, "exit": 60,
         "min_move": 5, "created_at": "2026-12-09T13:30:00Z", "stopped_at": None},
        {"event": "US_CPI", "pair": "GBP_USD", "mode": "fade", "entry": -1, "exit": 60,
         "min_move": 5, "created_at": "2026-12-09T13:30:00Z", "stopped_at": None},
        {"event": "US_CPI", "pair": "GBP_USD", "mode": "fade", "entry": 1, "exit": 60,
         "min_move": 5, "created_at": "2026-12-09T13:30:00"},
    ]}  # fmt: skip
    r = import_rules(db, data)
    assert r.added == 0 and len(r.problems) == 4
    assert "unknown event NOPE" in r.problems[0]
    assert "does not move EUR_USD" in r.problems[1]
    assert "time without a zone" in r.problems[3]
    with pytest.raises(ValueError, match="Not a paper rules file"):
        import_rules(db, {"rules": []})


def test_stopped_rule_gets_no_new_trades(db):
    saved, _ = add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)
    stop_rule(db, saved.id, SAVED + timedelta(hours=1))
    assert run_paper(db, lambda text: None, quotes, NOW) == []
    with db.connect() as conn:
        assert [r.id for r in list_rules(conn, active_only=True)] == []
        assert get_rule(conn, saved.id) is not None


def test_failed_send_records_nothing(db):
    add_rule(db, "US_CPI", "GBP_USD", FOLLOW_6_60, SAVED)

    def fail(text):
        raise RuntimeError("telegram down")

    with pytest.raises(RuntimeError):
        run_paper(db, fail, quotes, NOW)
    with db.connect() as conn:
        assert conn.execute(select(*PaperTrade.__table__.c)).first() is None


@responses.activate
def test_oanda_quotes_keeps_complete_candles_with_bid_and_ask():
    def candle(ts, complete):
        return {
            "time": ts,
            "mid": {"o": "1.3", "h": "1.31", "l": "1.29", "c": "1.30005"},
            "bid": {"o": "1.3", "h": "1.31", "l": "1.29", "c": "1.30000"},
            "ask": {"o": "1.3", "h": "1.31", "l": "1.29", "c": "1.30010"},
            "volume": 5,
            "complete": complete,
        }

    candles = [
        candle("2026-12-10T14:28:00.000000000Z", True),
        candle("2026-12-10T14:29:00.000000000Z", False),
    ]
    responses.get("https://oanda.test/v3/instruments/EUR_USD/candles", json={"candles": candles})
    fetch = oanda_quotes(OandaClient("https://oanda.test", "token"))
    got = fetch("EUR_USD", T, T + timedelta(minutes=60))
    assert got == [
        Quote(datetime(2026, 12, 10, 14, 28, tzinfo=UTC), D("1.30005"), D("1.30000"), D("1.30010"))
    ]
    assert "price=MBA" in responses.calls[0].request.url


def test_stored_quotes_reads_candles(db):
    from fxlens.db.models import Candle

    with db.begin() as conn:
        conn.execute(
            insert(Candle).values(
                instrument="GBP_USD", granularity="M1", ts_utc=T, o=BASE, h=BASE, l=BASE,
                c=BASE, bid_c=BASE, ask_c=BASE + PIP, volume=1, complete=True, source="test",
            )
        )  # fmt: skip
    got = stored_quotes(db)("GBP_USD", T, T + timedelta(minutes=1))
    assert got == [Quote(T, BASE, BASE, BASE + PIP)]


def test_cli_add_list_stop(monkeypatch, tmp_path, seeds_dir):
    from sqlalchemy import create_engine
    from typer.testing import CliRunner

    from fxlens.cli import app
    from fxlens.db.models import Base

    url = f"sqlite:///{tmp_path / 'cli.db'}"
    eng = create_engine(url)
    Base.metadata.create_all(eng)
    run_seed(eng, seeds_dir)
    monkeypatch.setenv("DATABASE_URL", url)
    runner = CliRunner(env={"COLUMNS": "200"})

    out = runner.invoke(app, ["paper", "list"])
    assert out.exit_code == 0 and "No rules yet" in out.output
    args = ["paper", "add", "--event", "US_CPI", "--mode", "fade", "--exit", "30"]
    out = runner.invoke(app, args)
    assert out.exit_code == 0, out.output
    assert "Rule 1 saved: CPI (headline and core): fade the move at T+1" in out.output
    assert "Already watching this rule as rule 1" in runner.invoke(app, args).output
    out = runner.invoke(app, ["paper", "add", "--event", "UK_CPI", "--pair", "EUR_USD"])
    assert out.exit_code == 2 and "does not move EUR_USD" in out.output
    out = runner.invoke(app, ["paper", "list"])
    assert "1  CPI (headline and core)" in out.output and "watching" in out.output
    assert "0 releases, 0 trades" in out.output
    out = runner.invoke(app, ["paper", "stop", "1"])
    assert out.exit_code == 0 and "Stopped rule 1" in out.output
    assert "stopped" in runner.invoke(app, ["paper", "list"]).output
    assert runner.invoke(app, ["paper", "stop", "9"]).exit_code == 2
    rules_file = tmp_path / "rules.json"
    out = runner.invoke(app, ["paper", "export", str(rules_file)])
    assert out.exit_code == 0 and "1 rules written" in out.output
    out = runner.invoke(app, ["paper", "import", str(rules_file)])
    assert out.exit_code == 0 and "0 added, 0 stopped, 1 already here" in out.output
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert runner.invoke(app, ["paper", "import", str(bad)]).exit_code == 2
    out = runner.invoke(app, ["paper", "delete", "1"])
    assert out.exit_code == 0 and "Deleted rule 1" in out.output
    assert "No rules yet" in runner.invoke(app, ["paper", "list"]).output
    eng.dispose()
