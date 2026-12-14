"""Settings read from the environment, with .env in the repo root loaded first."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import find_dotenv, load_dotenv


@dataclass(frozen=True)
class Settings:
    database_url: str


def load_settings() -> Settings:
    """Load .env (searching upwards from the current directory) and read settings.

    Variables already set in the environment win over values in .env.
    """
    load_dotenv(find_dotenv(usecwd=True))
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env in the repo root.")
    return Settings(database_url=database_url)


def find_seeds_dir(start: Path | None = None) -> Path:
    """Return the repo's seeds/ directory by walking up from `start` (default: cwd)."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / "seeds"
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError(f"No seeds/ directory found in {here} or any parent directory.")
