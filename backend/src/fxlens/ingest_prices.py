"""`fxlens ingest prices`: fetch OANDA candles and upsert them into the candles table."""

import json
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, and_, func, select

from fxlens.db.models import Candle, EventOccurrence
from fxlens.db.session import upsert
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_candles

CANDLE_KEY = ("instrument", "granularity", "ts_utc")


@dataclass(frozen=True)
class IngestResult:
    requests: int
    candles_received: int
    rows_in_range: int


def archive_path(raw_dir: Path, req: CandleRequest) -> Path:
    stamp = "%Y%m%dT%H%M%SZ"
    name = f"{req.start.strftime(stamp)}_{req.end.strftime(stamp)}.json"
    return raw_dir / "oanda" / req.instrument / req.granularity / name


def archive(raw_dir: Path, req: CandleRequest, payload: dict) -> None:
    """Save the raw response. Re-fetching the same range overwrites the same file."""
    path = archive_path(raw_dir, req)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def dedupe(rows: list[dict]) -> list[dict]:
    """Keep the last row per candle key, so one INSERT never touches a key twice."""
    return list({tuple(r[k] for k in CANDLE_KEY): r for r in rows}.values())


def count_rows(engine: Engine, req: CandleRequest) -> int:
    with engine.connect() as conn:
        return conn.scalar(
            select(func.count())
            .select_from(Candle)
            .where(
                and_(
                    Candle.instrument == req.instrument,
                    Candle.granularity == req.granularity,
                    Candle.ts_utc >= req.start,
                    Candle.ts_utc < req.end,
                )
            )
        )


def ingest_range(
    engine: Engine, client: OandaClient, req: CandleRequest, raw_dir: Path
) -> IngestResult:
    """Fetch a range in chunks, archive each response and upsert the candles."""
    return store_chunks(engine, req, client.fetch_range(req), raw_dir)


def store_chunks(
    engine: Engine,
    req: CandleRequest,
    chunks: Iterable[tuple[CandleRequest, dict]],
    raw_dir: Path,
) -> IngestResult:
    """Archive each fetched chunk and upsert its candles.

    Kept apart from the fetching so `fxlens update` can fetch windows in parallel and
    still do every database write from one thread. Incomplete candles are stored with
    complete=False and overwritten when a later run fetches the finished candle.
    """
    n_requests = 0
    n_candles = 0
    for chunk, payload in chunks:
        n_requests += 1
        archive(raw_dir, chunk, payload)
        rows = dedupe(parse_candles(payload, req.instrument, req.granularity))
        n_candles += len(rows)
        with engine.begin() as conn:
            upsert(
                conn,
                Candle.__table__,
                rows,
                key=CANDLE_KEY,
                update=[c.name for c in Candle.__table__.columns if c.name not in CANDLE_KEY],
            )
    return IngestResult(n_requests, n_candles, count_rows(engine, req))


def event_windows(
    engine: Engine,
    event_code: str,
    instrument: str,
    granularity: str,
    before: timedelta,
    after: timedelta,
    now: datetime,
    skip: Collection[datetime] = (),
) -> list[CandleRequest]:
    """One range per past release of an event: [T - before - 1 min, T + after + 1 min).

    The extra minute each side matches the M1 notebook, so the baseline candle and the
    last horizon are always included. Releases whose window has not finished are skipped,
    and so are those at a time in `skip`.
    """
    pad = timedelta(minutes=1)
    with engine.connect() as conn:
        releases = conn.scalars(
            select(EventOccurrence.release_at_utc)
            .where(EventOccurrence.event_code == event_code)
            .order_by(EventOccurrence.release_at_utc)
        ).all()
    windows = []
    for t in releases:
        t = t if t.tzinfo else t.replace(tzinfo=now.tzinfo)  # SQLite drops the zone
        if t + after + pad <= now and t not in skip:
            start, end = t - before - pad, t + after + pad
            windows.append(CandleRequest(instrument, granularity, start, end))
    return windows
