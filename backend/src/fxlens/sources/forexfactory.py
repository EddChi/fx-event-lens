"""Forex Factory weekly calendar feed (unofficial, no API key).

Feed: https://nfs.faireconomy.media/ff_calendar_thisweek.json, a JSON list of events for
the current week. Each event has title, country (a currency code such as USD), date (ISO
time with offset), impact (High, Medium, Low, Holiday), forecast and previous. Values are
display strings such as "0.3%" and may be empty. There are no actuals.

When requested too often the feed returns an HTML "Request Denied" page for about five
minutes instead of JSON. It updates about once an hour, so a few fetches a day is enough.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime

import requests

SOURCE = "forexfactory"
THIS_WEEK_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"


class FeedBlocked(RuntimeError):
    """The feed answered with something other than a JSON list, usually a rate limit page."""


@dataclass(frozen=True)
class CalendarEvent:
    title: str
    currency: str
    at_utc: datetime | None  # None if the feed's date could not be read
    impact: str
    forecast: str
    previous: str


def parse_feed_text(text: str) -> list[dict]:
    """Decode the raw response body. Raises FeedBlocked for the HTML rate limit page."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as err:
        snippet = " ".join(text.split())[:80]
        raise FeedBlocked(f"Forex Factory did not return JSON: {snippet!r}") from err
    if not isinstance(payload, list):
        raise FeedBlocked(f"Forex Factory returned {type(payload).__name__}, expected a list")
    return payload


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def parse_events(payload: list[dict]) -> list[CalendarEvent]:
    """Events from the feed, in feed order. Missing fields become empty strings."""
    return [
        CalendarEvent(
            title=str(row.get("title") or ""),
            currency=str(row.get("country") or ""),
            at_utc=_parse_time(row.get("date")),
            impact=str(row.get("impact") or ""),
            forecast=str(row.get("forecast") or ""),
            previous=str(row.get("previous") or ""),
        )
        for row in payload
    ]


def fetch_this_week(session: requests.Session | None = None, url: str = THIS_WEEK_URL) -> str:
    """One request for the current week. Returns the raw body so it can be archived as is."""
    resp = (session or requests.Session()).get(
        url, headers={"Accept": "application/json"}, timeout=30
    )
    if resp.status_code in (403, 429):
        raise FeedBlocked(f"Forex Factory answered HTTP {resp.status_code} (rate limited?)")
    resp.raise_for_status()
    return resp.text
