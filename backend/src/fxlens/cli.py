"""Command line entry point: `fxlens ...`. Every data change is an explicit command."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import typer

from fxlens.config import find_seeds_dir, load_oanda_settings, load_settings, raw_data_dir
from fxlens.db.session import make_engine
from fxlens.ingest_prices import event_windows, ingest_range
from fxlens.seed import run_seed
from fxlens.sources.oanda import GRANULARITY_SECONDS, CandleRequest, OandaClient

app = typer.Typer(help="FX Event Lens command line.", no_args_is_help=True)
ingest_app = typer.Typer(help="Fetch data from vendors into the database.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")


@app.callback()
def main() -> None:
    """FX Event Lens command line."""


@app.command()
def seed(
    seeds_dir: Annotated[
        Path | None,
        typer.Option(help="Folder with the seed CSVs. Default: the repo's seeds/ folder."),
    ] = None,
) -> None:
    """Load event definitions and central bank decision dates from seeds/."""
    folder = seeds_dir or find_seeds_dir()
    engine = make_engine(load_settings().database_url)
    result = run_seed(engine, folder)
    typer.echo(f"Seeded from {folder}")
    typer.echo(f"event_definitions: {result.event_definitions} rows")
    typer.echo(f"event_occurrences: {result.event_occurrences} rows")


def parse_utc(value: str) -> datetime:
    """Parse an ISO time and require it to be UTC, e.g. 2026-12-10T13:00Z."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as err:
        raise typer.BadParameter(f"{value!r} is not an ISO time, e.g. 2026-12-10T13:00Z") from err
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise typer.BadParameter(f"{value!r} must be in UTC, e.g. 2026-12-10T13:00Z")
    return parsed.astimezone(UTC)


@ingest_app.command("prices")
def ingest_prices(
    start: Annotated[
        str | None, typer.Option("--from", help="Range start in UTC, e.g. 2026-12-10T13:00Z.")
    ] = None,
    end: Annotated[str | None, typer.Option("--to", help="Range end in UTC (exclusive).")] = None,
    event: Annotated[
        str | None,
        typer.Option(help="Event code, e.g. US_FOMC. Fetches a window around each past release."),
    ] = None,
    before: Annotated[int, typer.Option(help="Minutes before each release.")] = 30,
    after: Annotated[int, typer.Option(help="Minutes after each release.")] = 120,
    instrument: Annotated[str, typer.Option(help="OANDA instrument.")] = "GBP_USD",
    granularity: Annotated[str, typer.Option(help="Candle size: S5, M1 or M5.")] = "M1",
) -> None:
    """Fetch OANDA candles for a time range, or around every past release of an event."""
    if granularity not in GRANULARITY_SECONDS:
        raise typer.BadParameter(f"granularity must be one of {sorted(GRANULARITY_SECONDS)}")
    if event and (start or end):
        raise typer.BadParameter("Give either --event, or --from and --to, not both.")
    if not event and not (start and end):
        raise typer.BadParameter("Give either --event, or both --from and --to.")

    engine = make_engine(load_settings().database_url)

    if event:
        requests = event_windows(
            engine,
            event,
            instrument,
            granularity,
            timedelta(minutes=before),
            timedelta(minutes=after),
            now=datetime.now(UTC),
        )
        if not requests:
            typer.echo(f"No past releases of {event} in the database. Run `fxlens seed` first?")
            raise typer.Exit(1)
    else:
        requests = [CandleRequest(instrument, granularity, parse_utc(start), parse_utc(end))]

    oanda = load_oanda_settings()
    client = OandaClient(oanda.api_url, oanda.api_token)
    raw_dir = raw_data_dir()
    for req in requests:
        result = ingest_range(engine, client, req, raw_dir)
        typer.echo(
            f"{req.instrument} {req.granularity} {req.start:%Y-%m-%d %H:%M} to "
            f"{req.end:%Y-%m-%d %H:%M} UTC: {result.candles_received} candles received, "
            f"{result.rows_in_range} rows stored ({result.requests} request(s))"
        )
