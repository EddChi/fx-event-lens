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
