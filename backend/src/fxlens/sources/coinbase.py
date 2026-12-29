"""Coinbase Exchange public market data: one-minute candles, no account or key needed.

Docs: https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles
A candle is [time, low, high, open, close, volume], newest first, where time is the start
of the minute in Unix seconds. A minute without a trade has no candle. One request returns
at most 300 candles, and public requests are limited to 10 a second.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal

import requests

from fxlens.domain.price_alerts import PriceBar
from fxlens.sources.http import retrying_session

BASE_URL = "https://api.exchange.coinbase.com"
MAX_CANDLES = 300


def parse_minutes(payload: list) -> list[PriceBar]:
    """Oldest first."""
    bars = [
        PriceBar(datetime.fromtimestamp(int(t), UTC), *(Decimal(v) for v in (o, h, low, c)))
        for t, low, h, o, c, *_ in payload
    ]
    return sorted(bars, key=lambda b: b.ts)


class CoinbaseClient:
    def __init__(self, base_url: str = BASE_URL, session: requests.Session | None = None):
        self.base_url = base_url
        self.session = session or retrying_session()

    def minutes(self, product: str, start: datetime, end: datetime) -> list[PriceBar]:
        """Minutes with a trade in [start, end), the unfinished one included."""
        if (end - start).total_seconds() > MAX_CANDLES * 60:
            raise ValueError(f"Coinbase returns at most {MAX_CANDLES} candles per request")
        resp = self.session.get(
            f"{self.base_url}/products/{product}/candles",
            params={
                "granularity": 60,
                "start": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            timeout=10,
        )
        resp.raise_for_status()
        # Read the numbers as written, not through binary floats.
        bars = parse_minutes(json.loads(resp.text, parse_float=Decimal))
        return [b for b in bars if start <= b.ts < end]
