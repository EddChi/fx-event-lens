"""Backtest: the rule, the spread cost, skips, the summary, the database run and the CLI."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import insert
from typer.testing import CliRunner

from fxlens.backtest import run_backtest, run_grid
from fxlens.db.models import Candle, EventOccurrence
from fxlens.domain.backtest import Quote, Rule, Trade, first_minute, simulate, summarise
from fxlens.seed import run_seed

T = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
BASE = Quote(T, D("1.30000"), D("1.29995"), D("1.30005"))  # 1 pip spread before
AT_ENTRY = Quote(T, D("1.29900"), D("1.29880"), D("1.29920"))  # 10 pips down, 4 pip spread
AT_EXIT = Quote(T, D("1.29600"), D("1.29595"), D("1.29605"))  # 40 pips down, 1 pip spread


def quotes(t0=T, entry=AT_ENTRY, exit_=AT_EXIT, last=59):
    """Candles every minute from T-10: the baseline before T, `entry` from T, `exit_` for
    the candle stamped T+`last` (whose close is the price at T+`last`+1)."""
    out = []
    for m in range(-10, last + 1):
        q = BASE if m < 0 else exit_ if m == last else entry
        out.append(Quote(t0 + timedelta(minutes=m), q.mid, q.bid, q.ask))
    return out


def test_follow_sells_at_the_bid_and_buys_back_at_the_ask():
    t = simulate(quotes(), T, Rule(entry=1, exit=60, mode="follow"))
    assert (t.side, t.signal, t.entry_price, t.exit_price) == (
        "short", D("-10.0"), D("1.29880"), D("1.29605"),
    )  # fmt: skip
    assert (t.gross, t.net) == (D("30.0"), D("27.5"))  # 2 + 0.5 pips of spread paid


def test_fade_buys_at_the_ask_and_sells_at_the_bid():
    t = simulate(quotes(), T, Rule(entry=1, exit=60, mode="fade"))
    assert (t.side, t.entry_price, t.exit_price) == ("long", D("1.29920"), D("1.29595"))
    assert (t.gross, t.net) == (D("-30.0"), D("-32.5"))


def test_small_move_is_no_trade():
    t = simulate(quotes(), T, Rule(entry=1, exit=60, min_move=D(11)))
    assert t.side is None and t.net is None
    assert t.signal == D("-10.0")
    assert t.skipped == "move under 11 pips at entry"


def test_missing_prices_are_no_trade():
    no_base = [q for q in quotes() if q.ts >= T]
    assert simulate(no_base, T, Rule(1, 60)).skipped == "no price just before the release"
    no_bid = [Quote(q.ts, q.mid, None, q.ask) for q in quotes()]
    assert simulate(no_bid, T, Rule(1, 60)).skipped == "no bid or ask price"
    short = [q for q in quotes() if q.ts < T + timedelta(minutes=30)]
    assert simulate(short, T, Rule(1, 60)).skipped == "no price at T+60"


@pytest.mark.parametrize(
    ("entry", "exit_", "mode"),
    [
        (0, 60, "follow"),
        (60, 60, "follow"),
        (1, 121, "follow"),
        (1, 60, "up"),
        (-1, 60, "fade"),
        (-21, 60, "buy_usd"),
        (-5, 0, "buy_usd"),
        (5, 5, "sell_usd"),
    ],  # fmt: skip
)
def test_rule_limits(entry, exit_, mode):
    with pytest.raises(ValueError):
        Rule(entry, exit_, mode)


def test_buy_usd_sells_the_pair_whatever_the_move():
    """Buying USD is selling GBP/USD. At T-1 the price is the baseline (bid 1.29995); at
    T+60 the ask is 1.29605: 39.0 pips after the spread, 40.0 before."""
    rule = Rule(entry=-1, exit=60, mode="buy_usd", min_move=D(50))
    assert rule.min_move == 0  # not used by fixed modes
    t = simulate(quotes(), T, rule)
    assert (t.side, t.signal, t.entry_price, t.exit_price) == (
        "short", None, D("1.29995"), D("1.29605"),
    )  # fmt: skip
    assert (t.gross, t.net) == (D("40.0"), D("39.0"))


def test_sell_usd_buys_the_pair():
    t = simulate(quotes(), T, Rule(entry=0, exit=60, mode="sell_usd"))
    assert (t.side, t.entry_price, t.exit_price) == ("long", D("1.30005"), D("1.29595"))
    assert (t.gross, t.net) == (D("-40.0"), D("-41.0"))


def test_fixed_mode_needs_a_price_at_entry():
    t = simulate(quotes(), T, Rule(entry=-15, exit=60, mode="buy_usd"))
    assert t.side is None and t.skipped == "no price at T-15"
    assert first_minute(Rule(-15, 60, "buy_usd")) == -25
    assert first_minute(Rule(1, 60)) == -10


def test_summary():
    def trade(gross, net):
        return Trade(T, "long", D(10), D(1), D(1), D(gross), D(net), None)

    skipped = Trade(T, None, D(1), None, None, None, None, "move under 5 pips at entry")
    s = summarise([trade(30, "27.5"), trade(-10, -12), trade(4, 2), skipped])
    assert (s.releases, s.trades, s.wins) == (4, 3, 2)
    assert (s.total_net, s.mean_net, s.median_net) == (D("17.5"), D("5.8"), D(2))
    assert (s.mean_gross, s.mean_cost, s.best, s.worst) == (D("8.0"), D("2.2"), D("27.5"), D(-12))
    assert summarise([skipped]).trades == 0
    assert s.t_score == D("0.50")  # mean 5.83, sample sd 20.03, n 3
    assert summarise([trade(1, 1), trade(1, 1)]).t_score is None


def test_t_score_matches_a_real_run():
    # US_CPI fade, entry 1, exit 60 on real data (18 Dec 2026): 22 trades, t about 0.84
    nets = [-20.1, 9.5, 17.8, 43.5, -13.3, 24.1, 21.0, 6.8, -6.3, -3.2, 3.7, 9.4, -0.3,
            -8.7, -16.4, 3.6, 32.0, 16.5, 31.2, -30.3, -5.6, -35.0]  # fmt: skip
    trades = [Trade(T, "long", D(10), D(1), D(1), D(str(v)), D(str(v)), None) for v in nets]
    s = summarise(trades)
    assert (s.total_net, s.mean_net, s.t_score) == (D("79.9"), D("3.6"), D("0.84"))


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    with engine.begin() as conn:
        releases = [
            ("US_CPI", T),
            ("US_RETAIL", T),  # same minute as CPI: one price move, one trade
            ("US_CPI", T - timedelta(days=30)),  # no candles stored
            ("US_CPI", datetime(2026, 12, 17, 13, 30, tzinfo=UTC)),  # not finished at NOW
        ]
        for code, at in releases:
            values = {"event_code": code, "release_at_utc": at, "source": "fred", "fetched_at": T}
            conn.execute(insert(EventOccurrence).values(**values))
        rows = [
            {"instrument": "GBP_USD", "granularity": "M1", "ts_utc": q.ts,
             "o": q.mid, "h": q.mid, "l": q.mid, "c": q.mid, "bid_c": q.bid, "ask_c": q.ask,
             "volume": 1, "complete": True, "source": "test"}
            for q in quotes()
        ]  # fmt: skip
        conn.execute(insert(Candle), rows)
    return engine


NOW = datetime(2026, 12, 17, 14, 0, tzinfo=UTC)


def test_run_over_the_database(db):
    r = run_backtest(db, Rule(1, 60), "GBP_USD", ["US_CPI", "US_RETAIL"], NOW)
    assert [(t.event_code, t.trade.release_at, t.trade.net) for t in r.trades] == [
        ("US_CPI", T, D("27.5"))
    ]
    assert r.no_candles == 1
    assert (r.summary.trades, r.summary.wins) == (1, 1)


def test_buy_usd_before_the_release_over_the_database(db):
    r = run_backtest(db, Rule(-5, 60, "buy_usd"), "GBP_USD", ["US_CPI"], NOW)
    assert [(t.trade.side, t.trade.net) for t in r.trades] == [("short", D("39.0"))]


def test_grid_matches_one_rule_at_a_time(db):
    # Each cell must be exactly what run_backtest gives for that rule, including the
    # release that is not finished for a long exit and the one with no candles.
    now = T + timedelta(minutes=45)  # T+30 trades have closed, T+60 ones have not
    modes = ("follow", "fade")
    rules = [Rule(e, x, m) for m in modes for e in (1, 5) for x in (2, 30, 60) if e < x]
    rules += [Rule(e, x, "buy_usd") for e in (-10, 0) for x in (5, 60)]
    for at in (NOW, now):
        grid = run_grid(db, rules, "GBP_USD", ["US_CPI", "US_RETAIL"], at)
        for rule, got in zip(rules, grid, strict=True):
            want = run_backtest(db, rule, "GBP_USD", ["US_CPI", "US_RETAIL"], at)
            assert got == want, rule
    assert run_grid(db, [], "GBP_USD", None, NOW) == []


def test_default_events_follow_the_pair(db):
    r = run_backtest(db, Rule(1, 60), "GBP_USD", None, NOW)
    assert len(r.trades) == 1
    with pytest.raises(ValueError):
        run_backtest(db, Rule(1, 60), "USD_JPY", None, NOW)


def test_cli(db, monkeypatch):
    from fxlens.cli import app

    monkeypatch.setenv("DATABASE_URL", str(db.url.render_as_string(hide_password=False)))
    monkeypatch.setattr("fxlens.config._load_env", lambda: None)
    result = CliRunner().invoke(
        app, ["backtest", "--event", "US_CPI", "--entry", "1", "--exit", "60"]
    )
    assert result.exit_code == 0, result.output
    assert "2026-12-10 13:30  US_CPI       short    -10.0    +30.0    +27.5" in result.output
    assert "1 trades from 1 releases, 1 won (100%)" in result.output
    assert "the spread cost 2.5 pips a trade on average" in result.output
    bad = CliRunner().invoke(app, ["backtest", "--entry", "5", "--exit", "5"])
    assert bad.exit_code == 2
    assert "Need 1 <= entry < exit" in bad.output
