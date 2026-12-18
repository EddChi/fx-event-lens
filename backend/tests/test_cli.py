import re

from typer.testing import CliRunner

from fxlens.cli import app

# Wide terminal so error boxes do not wrap words. CI forces colour, so strip ANSI codes.
runner = CliRunner(env={"COLUMNS": "200"})
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _output(result) -> str:
    return ANSI.sub("", result.output)


def test_ingest_prices_needs_event_or_range(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    result = runner.invoke(app, ["ingest", "prices"])
    assert result.exit_code != 0
    assert "Give either --event" in _output(result)


def test_ingest_prices_rejects_both_event_and_range(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    result = runner.invoke(
        app,
        ["ingest", "prices", "--event", "US_CPI", "--from", "2026-12-10T13:00Z", "--to", "x"],
    )
    assert result.exit_code != 0
    assert "not both" in _output(result)


def test_ingest_prices_rejects_non_utc_times(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 't.db'}")
    result = runner.invoke(
        app, ["ingest", "prices", "--from", "2026-12-10T13:00", "--to", "2026-12-10T14:00Z"]
    )
    assert result.exit_code != 0
    assert "must be in UTC" in _output(result)


def test_ingest_news_rejects_unknown_category(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    result = runner.invoke(app, ["ingest", "news", "--category", "stocks"])
    assert result.exit_code != 0
    assert "category must be one of" in _output(result)


def test_ingest_calendar_lists_high_impact_in_uk_time(monkeypatch, tmp_path):
    from pathlib import Path

    from sqlalchemy import create_engine

    from fxlens.db.models import Base

    feed = (Path(__file__).parent / "fixtures" / "ff_calendar_thisweek.json").read_text()
    url = f"sqlite:///{tmp_path / 't.db'}"
    Base.metadata.create_all(create_engine(url))
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr("fxlens.cli.fetch_this_week", lambda: feed)
    monkeypatch.setattr("fxlens.cli.raw_data_dir", lambda: tmp_path / "raw")
    result = runner.invoke(app, ["ingest", "calendar"])
    out = _output(result)
    assert result.exit_code == 0, out
    assert "7 events, stored as a new snapshot (1 snapshots in total)" in out
    assert "Wed 16 Dec 19:00  USD  Federal Funds Rate" in out
    assert "Thu 17 Dec 12:00  GBP  Official Bank Rate" in out
    assert "Unemployment Claims" not in out  # medium impact
    assert "ifo" not in out  # EUR


def test_ingest_news_fetches_each_category(monkeypatch, tmp_path):
    from fxlens.ingest_news import NewsResult

    calls = []

    def fake_ingest(engine, client, category, raw_dir, now):
        calls.append(category)
        return NewsResult(1, 1, len(calls))

    from sqlalchemy import create_engine

    from fxlens.db.models import Base

    url = f"sqlite:///{tmp_path / 't.db'}"
    Base.metadata.create_all(create_engine(url))
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("FINNHUB_API_KEY", "test-key")
    monkeypatch.setattr("fxlens.cli.ingest_news", fake_ingest)
    result = runner.invoke(app, ["ingest", "news"])
    assert result.exit_code == 0, _output(result)
    assert calls == ["forex", "general"]
    assert "Finnhub general news: 1 items received, 1 new, 2 news rows" in _output(result)


def test_database_down_is_a_short_message(monkeypatch, capsys):
    import pytest

    from fxlens.cli import app

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:1/nope")
    monkeypatch.setattr("fxlens.config._load_env", lambda: None)
    monkeypatch.setattr("sys.argv", ["fxlens", "backtest", "--event", "US_CPI"])
    with pytest.raises(SystemExit) as exit_info:
        app()
    assert exit_info.value.code == 1
    err = capsys.readouterr().err
    assert "Cannot reach the database" in err
    assert "docker compose up -d --wait" in err
    assert "Traceback" not in err
