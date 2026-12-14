"""Command line entry point: `fxlens ...`. Every data change is an explicit command."""

from pathlib import Path
from typing import Annotated

import typer

from fxlens.config import find_seeds_dir, load_settings
from fxlens.db.session import make_engine
from fxlens.seed import run_seed

app = typer.Typer(help="FX Event Lens command line.", no_args_is_help=True)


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
