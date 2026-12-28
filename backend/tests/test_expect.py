"""What to expect from the next release (spec section 35)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert
from typer.testing import CliRunner

from fxlens.api.app import create_app, get_now
from fxlens.cli import app as cli
from fxlens.compute_reactions import compute_reactions
from fxlens.db.models import Candle, EventOccurrence
from fxlens.domain.expect import Past, Size, bigger, expect, link, luck, size, tally
from fxlens.seed import run_seed

NOW = datetime(2026, 12, 28, tzinfo=UTC)


def test_luck_is_the_exact_chance_of_a_split_this_uneven():
    assert luck(0, 0) is None
    assert luck(5, 10) == 1
    assert luck(9, 10) == luck(1, 10) == pytest.approx(22 / 1024)
    assert luck(61, 71) < 1e-8


def test_a_pattern_holds_only_with_enough_releases_and_in_both_halves():
    assert tally([True] * 29).verdict == "few"
    assert tally([True] * 30).verdict == "holds"
    assert tally([False] * 30).verdict == "holds"  # always the other way is a pattern too
    assert tally([True, False] * 30).verdict == "luck"
    # 45 of 60 is far from luck, but all of it comes from the newer half.
    one_sided = [True] * 15 + [False] * 15 + [True] * 30
    assert luck(45, 60) < 0.01
    assert tally(one_sided).verdict == "luck"


def test_size_is_what_most_moves_stayed_within():
    moves = [D(n) * (-1) ** n for n in range(1, 11)]
    assert size(moves) == Size(10, D("5.5"), D(8))
    assert size([]) is None


def test_link_goes_by_rank():
    steady = [(D(n), D(n * n)) for n in range(1, 6)]
    assert link(steady) == pytest.approx(1)
    assert link([(D(n), D(-m)) for n, m in steady]) == pytest.approx(-1)
    assert link([(D(1), D(n)) for n in range(5)]) is None  # every surprise the same


def test_bigger_surprises_against_bigger_moves():
    pairs = [(D(n % 10), D(n % 10 * 3)) for n in range(40)]
    b = bigger(pairs)
    assert (b.releases, b.larger_from, b.verdict) == (40, D(5), "holds")
    assert (b.after_smaller, b.after_larger) == (D("6.0"), D("21.0"))
    # Most came in as forecast: any surprise at all is a larger one.
    assert bigger([(D(0), D(1))] * 3 + [(D("0.1"), D(9))]).larger_from == D("0.1")
    assert bigger([(D(0), D(1))] * 3) is None


def past(surprise, t1, t60) -> Past:
    return Past(NOW, surprise, D(t1), D(t60), D(2), D(5))


def test_expect_counts_beats_and_misses_apart():
    e = expect([past(D(1), 4, -1), past(D(2), 5, 6), past(D(-1), 3, -8), past(D(0), 9, 9)])
    assert (e.releases, e.stands_out.hits, e.stands_out.of) == (4, 4, 4)
    assert (e.up_t60.hits, e.up_t60.of) == (2, 4)
    s = e.surprises
    assert (s.beats_up_t1, s.misses_down_t1) == ((2, 2), (0, 1))
    assert (s.right_t1.hits, s.right_t1.of) == (2, 3)  # as forecast is neither
    assert (s.right_t60.hits, s.right_t60.of) == (2, 3)
    assert expect([past(None, 1, 1)]).surprises is None


def add_release(conn, code: str, at: datetime, jump: str, **figures) -> None:
    """The pair is still for half an hour, then moves by `jump` at once."""
    conn.execute(
        insert(EventOccurrence).values(
            event_code=code, release_at_utc=at, source="test", fetched_at=NOW, **figures
        )
    )
    rows = []
    for m in range(-31, 121):
        c = D("1.3") + (D(jump) if m >= 0 else 0)
        rows.append(
            {"instrument": "GBP_USD", "granularity": "M1", "ts_utc": at + timedelta(minutes=m),
             "o": c, "h": c, "l": c, "c": c, "bid_c": c, "ask_c": c,
             "volume": 1, "complete": True, "source": "test"}
        )  # fmt: skip
    conn.execute(insert(Candle), rows)


@pytest.fixture
def db(engine, seeds_dir):
    run_seed(engine, seeds_dir)
    beat = {"actual": D("0.4"), "forecast": D("0.3"), "unit": "% m/m"}
    with engine.begin() as conn:
        add_release(conn, "US_CPI", datetime(2020, 3, 11, 12, 30, tzinfo=UTC), "-0.0100", **beat)
        add_release(conn, "US_CPI", datetime(2026, 11, 10, 13, 30, tzinfo=UTC), "-0.0010", **beat)
        add_release(conn, "UK_CPI", datetime(2026, 11, 18, 7, 0, tzinfo=UTC), "0.0020", **beat)
    for code in ("US_CPI", "UK_CPI"):
        compute_reactions(engine, code, "GBP_USD", NOW)
    return engine


@pytest.fixture
def client(db):
    app = create_app(db)
    app.dependency_overrides[get_now] = lambda: NOW
    with TestClient(app) as c:
        yield c


def test_api_speaks_of_the_events_own_currency(client):
    us = client.get("/api/events/US_CPI/expect").json()
    assert (us["name"], us["currency"], us["releases"]) == ("CPI (headline and core)", "USD", 2)
    assert us["since"] == "2020-03-11T12:30:00Z"
    assert us["recent"] == {"releases": 1, "typical": 10.0, "most": 10.0}
    assert us["all_years"] == {"releases": 2, "typical": 55.0, "most": 100.0}
    assert us["shared"] == 0
    assert us["stands_out"] == {"hits": 2, "of": 2, "verdict": "few"}
    # GBP/USD fell, so the dollar gained, as a figure above forecast should make it.
    assert us["up_t60"]["hits"] == 2
    assert (us["surprises"]["beats"], us["surprises"]["beats_up"]) == (2, 2)
    assert us["surprises"]["right_t60"] == {"hits": 2, "of": 2, "verdict": "few"}

    uk = client.get("/api/events/UK_CPI/expect").json()
    assert (uk["currency"], uk["up_t60"]["hits"]) == ("GBP", 1)  # GBP/USD rose
    assert uk["surprises"] is None  # its past forecasts are not known


def test_api_without_releases(client):
    body = client.get("/api/events/UK_CPI/expect?pair=EUR_USD").json()
    assert (body["releases"], body["since"], body["recent"]) == (0, None, None)
    assert client.get("/api/events/NOPE/expect").status_code == 404


def test_command_lists_every_event_of_the_pair(db, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.setattr("fxlens.cli.make_engine", lambda url: db)
    result = CliRunner().invoke(cli, ["study", "expect"])
    assert result.exit_code == 0, result.output
    assert "US_CPI, GBP_USD: 2 releases since Mar 2020" in result.output
    assert "UK_GDP, GBP_USD: 0 releases since none" in result.output
    assert "went the surprise's way after 1 min" in result.output
