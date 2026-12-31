"""Settings read from the environment, with .env in the repo root loaded first.

Variables already set in the environment win over values in .env.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import find_dotenv, load_dotenv


@dataclass(frozen=True)
class Settings:
    database_url: str


@dataclass(frozen=True)
class OandaSettings:
    api_url: str
    api_token: str


def _load_env() -> None:
    load_dotenv(find_dotenv(usecwd=True))


def _require(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env in the repo root.")
    return value


def load_settings() -> Settings:
    _load_env()
    return Settings(database_url=_require("DATABASE_URL"))


def load_oanda_settings() -> OandaSettings:
    _load_env()
    return OandaSettings(
        api_url=os.environ.get("OANDA_API_URL") or "https://api-fxpractice.oanda.com",
        api_token=_require("OANDA_API_TOKEN"),
    )


def load_fred_api_key() -> str:
    _load_env()
    return _require("FRED_API_KEY")


def load_finnhub_api_key() -> str:
    _load_env()
    return _require("FINNHUB_API_KEY")


def load_finance_calendar_api_key() -> str:
    _load_env()
    return _require("FINANCE_CALENDAR_API_KEY")


def load_api_key() -> str:
    """Shared key between the Cloudflare Worker and the hosted API (docs/hosting.md)."""
    _load_env()
    return _require("FXLENS_API_KEY")


@dataclass(frozen=True)
class TelegramSettings:
    bot_token: str
    chat_id: str | None  # None until you have looked it up with `fxlens alerts chat-id`


def load_telegram_settings() -> TelegramSettings:
    _load_env()
    return TelegramSettings(
        bot_token=_require("TELEGRAM_BOT_TOKEN"),
        chat_id=os.environ.get("TELEGRAM_CHAT_ID") or None,
    )


def load_site_url() -> str | None:
    """Where the site is open, for links in Telegram messages. Without it they have none."""
    _load_env()
    return os.environ.get("SITE_URL", "").rstrip("/") or None


def find_repo_root(start: Path | None = None) -> Path:
    """Return the repo root (the folder holding seeds/) by walking up from `start` or cwd."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / "seeds").is_dir():
            return folder
    raise FileNotFoundError(f"No seeds/ directory found in {here} or any parent directory.")


def find_seeds_dir(start: Path | None = None) -> Path:
    return find_repo_root(start) / "seeds"


def raw_data_dir(start: Path | None = None) -> Path:
    """Where raw vendor responses are archived. Git-ignored (data/)."""
    return find_repo_root(start) / "data" / "raw"
