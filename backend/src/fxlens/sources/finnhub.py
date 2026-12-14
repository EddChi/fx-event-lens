"""Finnhub market news.

Docs: https://finnhub.io/docs/api/market-news. GET /news?category=forex returns a JSON
list of items with id, datetime (Unix seconds), headline, summary, source, url, category,
related and image. The key goes in the X-Finnhub-Token header so it never appears in a URL.
The free plan is for personal, non-commercial use. In a live run on 14 Dec 2026 the forex
category returned 1 item and general returned 100, so the command fetches both.
"""

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime

import requests

from fxlens.sources.http import retrying_session

SOURCE = "finnhub"
BASE_URL = "https://finnhub.io/api/v1"
CATEGORIES = ("forex", "general", "crypto", "merger")


class FinnhubError(RuntimeError):
    pass


@dataclass(frozen=True)
class NewsRow:
    id: str
    published_at_utc: datetime
    headline: str
    summary: str | None
    source: str
    url: str | None
    category: str | None


TAG = re.compile(r"<[^>]+>")


def plain_text(value: object) -> str:
    """Strip HTML tags and entities. Some sources send summaries as HTML paragraphs."""
    text = TAG.sub(" ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _clip(value: object, limit: int) -> str:
    return str(value or "")[:limit]


def parse_news(payload: list[dict]) -> list[NewsRow]:
    """Items with an id, a time and a headline. Others are skipped."""
    rows = []
    for item in payload:
        if not item.get("id") or not item.get("datetime") or not item.get("headline"):
            continue
        rows.append(
            NewsRow(
                id=_clip(item["id"], 64),
                published_at_utc=datetime.fromtimestamp(int(item["datetime"]), tz=UTC),
                headline=plain_text(item["headline"]),
                summary=plain_text(item.get("summary")) or None,
                source=_clip(item.get("source"), 128),
                url=str(item.get("url") or "") or None,
                category=_clip(item.get("category"), 32) or None,
            )
        )
    return rows


class FinnhubClient:
    def __init__(
        self, api_key: str, session: requests.Session | None = None, base_url: str = BASE_URL
    ):
        if not api_key:
            raise ValueError("FINNHUB_API_KEY is empty")
        self.api_key = api_key
        self.session = session or retrying_session()
        self.base_url = base_url.rstrip("/")

    def news(self, category: str = "forex", min_id: int = 0) -> list[dict]:
        resp = self.session.get(
            f"{self.base_url}/news",
            params={"category": category, "minId": min_id},
            headers={"X-Finnhub-Token": self.api_key},
            timeout=30,
        )
        if resp.status_code in (401, 403):
            raise FinnhubError(
                f"Finnhub refused the request (HTTP {resp.status_code}). Check FINNHUB_API_KEY, "
                f"or your plan may not include category={category}."
            )
        if resp.status_code == 429:
            raise FinnhubError("Finnhub rate limit hit (HTTP 429). Wait a minute and retry.")
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list):
            raise FinnhubError(f"Finnhub returned {type(payload).__name__}, expected a list")
        return payload
