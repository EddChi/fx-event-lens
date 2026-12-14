"""`fxlens ingest news`: fetch the latest Finnhub headlines into news_items.

Items are keyed on the vendor id and inserted only once, so re-running keeps the first
fetched_at and never duplicates a headline. Each response is archived under
data/raw/finnhub/.
"""

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import Engine, func, select

from fxlens.db.models import NewsItem
from fxlens.db.session import upsert
from fxlens.sources.finnhub import FinnhubClient, parse_news

STAMP = "%Y%m%dT%H%M%SZ"


@dataclass(frozen=True)
class NewsResult:
    received: int
    new_rows: int
    total_rows: int


def archive(raw_dir: Path, category: str, fetched_at: datetime, payload: list) -> Path:
    path = raw_dir / "finnhub" / "news" / category / f"{fetched_at.strftime(STAMP)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _count(engine: Engine) -> int:
    with engine.connect() as conn:
        return conn.scalar(select(func.count()).select_from(NewsItem))


def ingest_news(
    engine: Engine, client: FinnhubClient, category: str, raw_dir: Path, now: datetime
) -> NewsResult:
    payload = client.news(category)
    archive(raw_dir, category, now, payload)
    rows = {r.id: {**asdict(r), "fetched_at": now} for r in parse_news(payload)}
    before = _count(engine)
    with engine.begin() as conn:
        upsert(conn, NewsItem.__table__, list(rows.values()), key=("id",))
    after = _count(engine)
    return NewsResult(len(payload), after - before, after)
