"""OANDA v20 REST client for historical candles.

Docs: https://developer.oanda.com/rest-live-v20/instrument-ep
"""

import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import requests

from fxlens.sources.http import retrying_session

SOURCE = "oanda"

# Seconds per candle for the granularities we use.
GRANULARITY_SECONDS = {"S5": 5, "M1": 60, "M5": 300}

# OANDA returns at most 5000 candles per request. Stay below it.
MAX_CANDLES_PER_REQUEST = 4000


@dataclass(frozen=True)
class CandleRequest:
    instrument: str
    granularity: str
    start: datetime
    end: datetime  # exclusive: a candle stamped `end` is not included


def parse_oanda_time(value: str) -> datetime:
    """Parse OANDA's RFC3339 timestamps, which carry nanoseconds, to an aware UTC datetime."""
    if not value.endswith("Z"):
        raise ValueError(f"Expected a UTC timestamp ending in Z, got {value!r}")
    whole, _, fraction = value[:-1].partition(".")
    micro = int((fraction + "000000")[:6]) if fraction else 0
    return datetime.fromisoformat(whole).replace(microsecond=micro, tzinfo=UTC)


def format_oanda_time(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Datetimes sent to OANDA must be timezone-aware")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def split_range(req: CandleRequest) -> list[CandleRequest]:
    """Split a range into chunks that each fit in one OANDA request."""
    if req.granularity not in GRANULARITY_SECONDS:
        raise ValueError(f"Unsupported granularity {req.granularity!r}")
    if req.end <= req.start:
        raise ValueError("end must be after start")
    step = timedelta(seconds=GRANULARITY_SECONDS[req.granularity] * MAX_CANDLES_PER_REQUEST)
    chunks = []
    cursor = req.start
    while cursor < req.end:
        chunk_end = min(cursor + step, req.end)
        chunks.append(CandleRequest(req.instrument, req.granularity, cursor, chunk_end))
        cursor = chunk_end
    return chunks


def parse_candles(payload: dict, instrument: str, granularity: str) -> list[dict]:
    """Turn an OANDA candles response (price=MBA) into rows for the candles table."""
    rows = []
    for c in payload.get("candles", []):
        mid = c["mid"]
        rows.append(
            {
                "instrument": instrument,
                "granularity": granularity,
                "ts_utc": parse_oanda_time(c["time"]),
                "o": Decimal(mid["o"]),
                "h": Decimal(mid["h"]),
                "l": Decimal(mid["l"]),
                "c": Decimal(mid["c"]),
                "bid_c": Decimal(c["bid"]["c"]) if "bid" in c else None,
                "ask_c": Decimal(c["ask"]["c"]) if "ask" in c else None,
                "volume": int(c["volume"]),
                "complete": bool(c["complete"]),
                "source": SOURCE,
            }
        )
    return rows


class OandaClient:
    def __init__(self, base_url: str, token: str, session: requests.Session | None = None):
        if not token:
            raise ValueError("OANDA_API_TOKEN is empty")
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._given = session
        if session is not None:
            session.headers["Authorization"] = f"Bearer {token}"
        self._local = threading.local()

    @property
    def session(self) -> requests.Session:
        """A given session, or one per thread so parallel fetches never share a Session."""
        if self._given is not None:
            return self._given
        if not hasattr(self._local, "session"):
            s = retrying_session()
            s.headers["Authorization"] = f"Bearer {self._token}"
            self._local.session = s
        return self._local.session

    def fetch(self, req: CandleRequest) -> dict:
        """One request. The range must fit in a single response (see split_range)."""
        resp = self.session.get(
            f"{self.base_url}/v3/instruments/{req.instrument}/candles",
            params={
                "granularity": req.granularity,
                "price": "MBA",
                "from": format_oanda_time(req.start),
                "to": format_oanda_time(req.end),
            },
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def fetch_range(self, req: CandleRequest) -> Iterator[tuple[CandleRequest, dict]]:
        """Fetch a range of any length, one chunk at a time."""
        for chunk in split_range(req):
            yield chunk, self.fetch(chunk)
