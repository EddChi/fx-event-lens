from typer.testing import CliRunner

from fxlens.cli import app

runner = CliRunner()


def test_ingest_prices_needs_event_or_range(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    result = runner.invoke(app, ["ingest", "prices"])
    assert result.exit_code != 0
    assert "--event" in result.output


def test_ingest_prices_rejects_both_event_and_range(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    result = runner.invoke(
        app,
        ["ingest", "prices", "--event", "US_CPI", "--from", "2026-12-10T13:00Z", "--to", "x"],
    )
    assert result.exit_code != 0


def test_ingest_prices_rejects_non_utc_times(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 't.db'}")
    result = runner.invoke(
        app, ["ingest", "prices", "--from", "2026-12-10T13:00", "--to", "2026-12-10T14:00Z"]
    )
    assert result.exit_code != 0
    assert "UTC" in result.output
