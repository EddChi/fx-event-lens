"""Read-only REST API (spec section 6.3). It only reads the database; every data change
is a CLI command. Run it with `fxlens serve`, then open http://127.0.0.1:8000/docs.
"""

from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, and_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from fxlens.api.schemas import (
    CandleOut,
    EventHistory,
    Health,
    Metrics,
    NewsOut,
    PastRelease,
    RunOut,
    UpcomingEvent,
    Window,
)
from fxlens.config import load_settings
from fxlens.db.models import (
    CalendarSnapshot,
    Candle,
    EventDefinition,
    EventOccurrence,
    NewsItem,
    ReactionMetric,
)
from fxlens.db.runs import last_runs
from fxlens.db.session import make_engine
from fxlens.domain.calendar import event_code_for
from fxlens.domain.news_filter import mentions
from fxlens.sources.forexfactory import parse_events
from fxlens.sources.oanda import GRANULARITY_SECONDS

INSTRUMENT = "GBP_USD"


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def _num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _csv(value: str | None) -> set[str]:
    return {v.strip().upper() for v in (value or "").split(",") if v.strip()}


def get_now() -> datetime:
    """Current time. Tests override this dependency."""
    return datetime.now(UTC)


def create_app(engine: Engine | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine or make_engine(load_settings().database_url)
        yield

    app = FastAPI(
        title="FX Event Lens",
        description="GBP/USD price reactions around economic releases. Read-only.",
        version="0.1.0",
        lifespan=lifespan,
    )

    def get_session(request: Request) -> Iterator[Session]:
        with Session(request.app.state.engine) as session:
            yield session

    Conn = Annotated[Session, Depends(get_session)]
    Now = Annotated[datetime, Depends(get_now)]

    @app.get("/api/events/upcoming", response_model=list[UpcomingEvent])
    def upcoming(
        conn: Conn,
        now: Now,
        days: Annotated[int, Query(ge=1, le=60)] = 7,
        ccy: Annotated[str, Query(description="Comma separated, e.g. USD,GBP")] = "USD,GBP",
        impact: Annotated[str, Query(description="Comma separated: high, medium, low")] = "high",
    ) -> list[UpcomingEvent]:
        """Events from now to `days` ahead: the latest Forex Factory snapshot (with forecast
        and previous), plus seeded central bank dates the snapshot does not cover."""
        currencies, impacts = _csv(ccy), {i.lower() for i in _csv(impact)}
        end = now + timedelta(days=days)

        tracked = conn.execute(
            select(EventOccurrence.id, EventOccurrence.event_code, EventOccurrence.release_at_utc)
            .join(EventDefinition)
            .where(
                and_(EventOccurrence.release_at_utc >= now, EventOccurrence.release_at_utc < end)
            )
        ).all()
        occ_ids = {(code, _utc(t)): occ_id for occ_id, code, t in tracked}

        out: list[UpcomingEvent] = []
        latest = conn.scalar(
            select(CalendarSnapshot.raw_json).order_by(CalendarSnapshot.id.desc()).limit(1)
        )
        for e in parse_events(latest or []):
            if e.at_utc is None or not (now <= e.at_utc < end):
                continue
            if e.currency not in currencies or e.impact.lower() not in impacts:
                continue
            code = event_code_for(e.currency, e.title)
            out.append(
                UpcomingEvent(
                    release_at_utc=e.at_utc,
                    currency=e.currency,
                    title=e.title,
                    impact=e.impact.lower(),
                    forecast=e.forecast or None,
                    previous=e.previous or None,
                    event_code=code,
                    occurrence_id=occ_ids.get((code, e.at_utc)),
                    source="forexfactory",
                )
            )

        covered = {(u.event_code, u.release_at_utc) for u in out}
        definitions = {d.code: d for d in conn.scalars(select(EventDefinition))}
        for (code, t), occ_id in occ_ids.items():
            d = definitions[code]
            if (code, t) in covered or d.currency not in currencies or d.impact not in impacts:
                continue
            out.append(
                UpcomingEvent(
                    release_at_utc=t,
                    currency=d.currency,
                    title=d.name,
                    impact=d.impact,
                    forecast=None,
                    previous=None,
                    event_code=code,
                    occurrence_id=occ_id,
                    source="seed",
                )
            )
        return sorted(out, key=lambda u: (u.release_at_utc, u.currency, u.title))

    @app.get("/api/events/{code}/history", response_model=EventHistory)
    def history(
        code: str, conn: Conn, now: Now, limit: Annotated[int, Query(ge=1, le=100)] = 8
    ) -> EventHistory:
        """The latest past releases of an event, newest first, with reaction metrics."""
        d = conn.get(EventDefinition, code)
        if d is None:
            raise HTTPException(404, f"Unknown event code {code!r}")
        rows = conn.execute(
            select(EventOccurrence, ReactionMetric)
            .outerjoin(
                ReactionMetric,
                and_(
                    ReactionMetric.occurrence_id == EventOccurrence.id,
                    ReactionMetric.instrument == INSTRUMENT,
                ),
            )
            .where(and_(EventOccurrence.event_code == code, EventOccurrence.release_at_utc <= now))
            .order_by(EventOccurrence.release_at_utc.desc())
            .limit(limit)
        ).all()
        releases = []
        for occ, m in rows:
            metrics = None
            if m is not None:
                metrics = Metrics(
                    instrument=m.instrument,
                    **{k: _num(v) for k, v in _metric_values(m).items()},
                    null_reason=m.null_reason,
                    computed_at=_utc(m.computed_at),
                )
            releases.append(
                PastRelease(
                    occurrence_id=occ.id,
                    release_at_utc=_utc(occ.release_at_utc),
                    actual=_num(occ.actual),
                    forecast=_num(occ.forecast),
                    previous=_num(occ.previous),
                    unit=occ.unit,
                    metrics=metrics,
                )
            )
        return EventHistory(
            code=d.code,
            name=d.name,
            currency=d.currency,
            impact=d.impact,
            release_time_local=d.release_time_local,
            release_tz=d.release_tz,
            time_verified=d.time_verified,
            releases=releases,
        )

    @app.get("/api/occurrences/{occurrence_id}/window", response_model=Window)
    def window(
        occurrence_id: int,
        conn: Conn,
        before: Annotated[int, Query(ge=0, le=24 * 60, description="Minutes")] = 30,
        after: Annotated[int, Query(ge=1, le=24 * 60, description="Minutes")] = 120,
        gran: Annotated[str, Query(description="S5, M1 or M5")] = "M1",
    ) -> Window:
        """Stored candles around one release, for the chart. Nothing is fetched here: if
        the list is empty, run `fxlens ingest prices` for that event first."""
        if gran not in GRANULARITY_SECONDS:
            raise HTTPException(422, f"gran must be one of {sorted(GRANULARITY_SECONDS)}")
        occ = conn.get(EventOccurrence, occurrence_id)
        if occ is None:
            raise HTTPException(404, f"No occurrence with id {occurrence_id}")
        t0 = _utc(occ.release_at_utc)
        candles = conn.scalars(
            select(Candle)
            .where(
                and_(
                    Candle.instrument == INSTRUMENT,
                    Candle.granularity == gran,
                    Candle.ts_utc >= t0 - timedelta(minutes=before),
                    Candle.ts_utc < t0 + timedelta(minutes=after),
                )
            )
            .order_by(Candle.ts_utc)
        )
        return Window(
            occurrence_id=occ.id,
            event_code=occ.event_code,
            release_at_utc=t0,
            instrument=INSTRUMENT,
            granularity=gran,
            candles=[
                CandleOut(
                    ts_utc=_utc(c.ts_utc),
                    o=float(c.o),
                    h=float(c.h),
                    l=float(c.l),
                    c=float(c.c),
                    bid_c=_num(c.bid_c),
                    ask_c=_num(c.ask_c),
                    volume=c.volume,
                    complete=c.complete,
                )
                for c in candles
            ],
        )

    @app.get("/api/news", response_model=list[NewsOut])
    def news(
        conn: Conn,
        now: Now,
        ccy: Annotated[
            str | None, Query(description="Comma separated, e.g. GBP. Empty means all.")
        ] = None,
        hours: Annotated[int, Query(ge=1, le=24 * 14)] = 24,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[NewsOut]:
        """Headlines from the last `hours`, newest first. `ccy` keeps headlines whose text
        mentions that currency (keyword match, see domain/news_filter.py)."""
        currencies = _csv(ccy)
        rows = conn.scalars(
            select(NewsItem)
            .where(NewsItem.published_at_utc >= now - timedelta(hours=hours))
            .order_by(NewsItem.published_at_utc.desc(), NewsItem.id)
        )
        out = []
        for n in rows:
            body = f"{n.headline} {n.summary or ''}"
            if currencies and not any(mentions(body, c) for c in currencies):
                continue
            out.append(
                NewsOut(
                    id=n.id,
                    published_at_utc=_utc(n.published_at_utc),
                    headline=n.headline,
                    summary=n.summary,
                    source=n.source,
                    url=n.url,
                    category=n.category,
                )
            )
            if len(out) >= limit:
                break
        return out

    @app.get("/api/health", response_model=Health)
    def health(request: Request):
        """Database status and the last successful run of each CLI command."""
        try:
            with request.app.state.engine.connect() as conn:
                conn.execute(text("select 1"))
                runs = [
                    RunOut(command=r.command, finished_at=_utc(r.finished_at), summary=r.summary)
                    for r in last_runs(conn)
                ]
        except SQLAlchemyError as err:
            return JSONResponse(
                status_code=503,
                content={"database": f"error: {type(err).__name__}", "last_runs": []},
            )
        return Health(database="ok", last_runs=runs)

    return app


def _metric_values(m: ReactionMetric) -> dict[str, Decimal | None]:
    return {
        "pips_t1": m.pips_t1,
        "pips_t5": m.pips_t5,
        "pips_t15": m.pips_t15,
        "pips_t60": m.pips_t60,
        "max_up_60": m.max_up_60,
        "max_down_60": m.max_down_60,
        "range_60": m.range_60,
    }


app = create_app()
