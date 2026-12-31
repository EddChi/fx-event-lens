"""REST API (spec section 6.3). It reads the database and never calls a vendor. The only
writes are paper trading rules (spec section 23), price alerts (section 38) and Eddy's own
Coinbase trades (section 40); every other data change is a CLI command. Run it with
`fxlens serve`, then open http://127.0.0.1:8000/docs.
"""

import secrets
import statistics
from collections.abc import Iterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import takewhile
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, and_, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from fxlens.api.schemas import (
    Backtest,
    BacktestGrid,
    BacktestRule,
    BacktestSummary,
    BacktestTrade,
    CandleOut,
    EventChoice,
    EventExpect,
    EventHistory,
    EventPaths,
    EventSpread,
    EventSummary,
    ExpectBigger,
    ExpectSize,
    ExpectSurprises,
    ExpectTally,
    GridCell,
    Health,
    Metrics,
    NewsOut,
    Outlook,
    OutlookCallOut,
    OutlookCheck,
    OutlookHitRate,
    OutlookPast,
    OutlookSide,
    PaperRuleIn,
    PaperRuleOut,
    PaperSaved,
    PaperTradeOut,
    PastRelease,
    PriceAlertIn,
    PriceAlertOut,
    ReleasePath,
    RunOut,
    SpikeOrder,
    Spikes,
    SpikeTradeOut,
    SpreadMinute,
    SpreadRelease,
    SurpriseGroup,
    SurpriseStudy,
    SurpriseTrades,
    TradeGroup,
    TradeHolding,
    TradesImported,
    TradesIn,
    TradesOut,
    TradeTrip,
    UpcomingEvent,
    Window,
)
from fxlens.backtest import run_backtest, run_grid
from fxlens.config import load_settings
from fxlens.db.models import (
    Candle,
    EventDefinition,
    EventOccurrence,
    NewsItem,
    NewsSentiment,
    OutlookCall,
    PaperTrade,
    ReactionMetric,
)
from fxlens.db.runs import last_runs
from fxlens.db.session import make_engine
from fxlens.domain import outlook as lean
from fxlens.domain.backtest import (
    FIXED_MODES,
    MAX_EXIT_MINUTES,
    MIN_ENTRY_MINUTES,
    Rule,
    Summary,
)
from fxlens.domain.backtest import summarise as summarise_trades
from fxlens.domain.coinbase import Group, UnknownFile, tally
from fxlens.domain.expect import Size, Tally
from fxlens.domain.news_filter import mentions, region
from fxlens.domain.paths import PATH_MINUTES
from fxlens.domain.price_alerts import Level, Move
from fxlens.domain.spikes import STAKE
from fxlens.domain.transforms import published, surprise
from fxlens.expect import run_expect
from fxlens.pairs import DEFAULT_PAIR, PAIRS
from fxlens.paper import (
    NotStopped,
    SavedRule,
    add_rule,
    delete_rule,
    describe,
    list_rules,
    stop_rule,
    trades_for,
)
from fxlens.paths import event_paths
from fxlens.price_alerts import SavedAlert, add_alert, delete_alert, list_alerts
from fxlens.recent import RECENT_FROM
from fxlens.sentiment import MODEL as SENTIMENT_MODEL
from fxlens.shared import shared_minutes
from fxlens.sources.oanda import GRANULARITY_SECONDS
from fxlens.spikes import START as SPIKES_START
from fxlens.spikes import load_record
from fxlens.spread import event_spreads
from fxlens.surprise_study import STUDY_EVENTS, run_study
from fxlens.trades import delete_all, import_export, trade_record
from fxlens.upcoming import coming_events

GRID_MAX = 12  # entry or exit times in one grid request

PairQuery = Annotated[
    str, Query(description=f"Currency pair: {', '.join(PAIRS)}. Default {DEFAULT_PAIR}.")
]


def _pair(value: str) -> str:
    pair = value.upper()
    if pair not in PAIRS:
        raise HTTPException(422, f"pair must be one of {sorted(PAIRS)}")
    return pair


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


def _num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _median(values: list[Decimal]) -> Decimal | None:
    return statistics.median(values).quantize(Decimal("0.1")) if values else None


def _csv(value: str | None) -> set[str]:
    return {v.strip().upper() for v in (value or "").split(",") if v.strip()}


def get_now() -> datetime:
    """Current time. Tests override this dependency."""
    return datetime.now(UTC)


def create_app(engine: Engine | None = None, api_key: str | None = None) -> FastAPI:
    """Build the API. With `api_key`, every request must send it as x-fxlens-key."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine or make_engine(load_settings().database_url)
        yield

    app = FastAPI(
        title="FX Event Lens",
        description="GBP/USD and EUR/USD price reactions around economic releases. Reads only, "
        "except saving and deleting paper trading rules, price alerts and trades.",
        version="0.1.0",
        lifespan=lifespan,
    )

    if api_key:

        @app.middleware("http")
        async def check_key(request: Request, call_next):
            sent = request.headers.get("x-fxlens-key", "")
            if not secrets.compare_digest(sent.encode(), api_key.encode()):
                return JSONResponse(status_code=401, content={"detail": "Missing or wrong key."})
            return await call_next(request)

    def get_session(request: Request) -> Iterator[Session]:
        with Session(request.app.state.engine) as session:
            yield session

    Conn = Annotated[Session, Depends(get_session)]
    Now = Annotated[datetime, Depends(get_now)]

    @app.get("/api/events", response_model=list[EventSummary])
    def events(conn: Conn, now: Now, pair: PairQuery = DEFAULT_PAIR) -> list[EventSummary]:
        """Every tracked event in the pair's currencies, with how many releases are stored
        since 2025 and how big the move usually is (median size after 60 minutes, median range)."""
        pair = _pair(pair)
        defs = conn.scalars(
            select(EventDefinition)
            .where(EventDefinition.currency.in_(PAIRS[pair]))
            .order_by(EventDefinition.currency.desc(), EventDefinition.name)
        ).all()
        out = []
        for d in defs:
            past = and_(
                EventOccurrence.event_code == d.code,
                EventOccurrence.release_at_utc <= now,
                EventOccurrence.release_at_utc >= RECENT_FROM,
            )
            count, last = conn.execute(
                select(func.count(), func.max(EventOccurrence.release_at_utc)).where(past)
            ).one()
            moves = conn.execute(
                select(ReactionMetric.pips_t60, ReactionMetric.range_60)
                .join(EventOccurrence, EventOccurrence.id == ReactionMetric.occurrence_id)
                .where(past, ReactionMetric.instrument == pair)
            ).all()
            sizes = [abs(t60) for t60, _ in moves if t60 is not None]
            ranges = [r for _, r in moves if r is not None]
            out.append(
                EventSummary(
                    code=d.code,
                    name=d.name,
                    currency=d.currency,
                    impact=d.impact,
                    releases=count,
                    last_release_at_utc=_utc(last) if last else None,
                    reactions=len(sizes),
                    median_size_t60=_num(_median(sizes)),
                    median_range_60=_num(_median(ranges)),
                )
            )
        return out

    @app.get("/api/events/upcoming", response_model=list[UpcomingEvent])
    def upcoming(
        conn: Conn,
        now: Now,
        days: Annotated[int, Query(ge=1, le=60)] = 7,
        ccy: Annotated[str, Query(description="Comma separated, e.g. USD,GBP")] = "USD,GBP",
        impact: Annotated[str, Query(description="Comma separated: high, medium, low")] = "high",
    ) -> list[UpcomingEvent]:
        """Events from now to `days` ahead: the latest Forex Factory snapshot (with forecast
        and previous), then seeded and official dates of the tracked events for the weeks
        it does not cover (spec section 29)."""
        currencies, impacts = _csv(ccy), {i.lower() for i in _csv(impact)}
        events = coming_events(conn, now, now + timedelta(days=days), currencies, impacts)
        return [UpcomingEvent(**asdict(e)) for e in events]

    @app.get("/api/events/{code}/history", response_model=EventHistory)
    def history(
        code: str,
        conn: Conn,
        now: Now,
        limit: Annotated[int, Query(ge=1, le=1000)] = 8,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> EventHistory:
        """The latest past releases of an event, newest first, with reaction metrics for
        `pair`. Metrics are null for an event outside the pair's currencies."""
        pair = _pair(pair)
        d = conn.get(EventDefinition, code)
        if d is None:
            raise HTTPException(404, f"Unknown event code {code!r}")
        past = and_(EventOccurrence.event_code == code, EventOccurrence.release_at_utc <= now)
        total, oldest = conn.execute(
            select(func.count(), func.min(EventOccurrence.release_at_utc)).where(past)
        ).one()
        rows = conn.execute(
            select(EventOccurrence, ReactionMetric)
            .outerjoin(
                ReactionMetric,
                and_(
                    ReactionMetric.occurrence_id == EventOccurrence.id,
                    ReactionMetric.instrument == pair,
                ),
            )
            .where(past)
            .order_by(EventOccurrence.release_at_utc.desc())
            .limit(limit)
        ).all()
        shared = shared_minutes(conn, code)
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
                    actual_published=_num(published(occ.actual, occ.unit)),
                    forecast=_num(occ.forecast),
                    surprise=_num(surprise(occ.actual, occ.forecast, occ.unit)),
                    previous=_num(occ.previous),
                    unit=occ.unit,
                    metrics=metrics,
                    shared_with=shared.get(_utc(occ.release_at_utc), []),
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
            total=total,
            oldest_at_utc=_utc(oldest) if oldest else None,
            releases=releases,
        )

    @app.get("/api/occurrences/{occurrence_id}/window", response_model=Window)
    def window(
        occurrence_id: int,
        conn: Conn,
        before: Annotated[int, Query(ge=0, le=24 * 60, description="Minutes")] = 30,
        after: Annotated[int, Query(ge=1, le=24 * 60, description="Minutes")] = 120,
        gran: Annotated[str, Query(description="S5, M1 or M5")] = "M1",
        pair: PairQuery = DEFAULT_PAIR,
    ) -> Window:
        """Stored candles of `pair` around one release, for the chart. Nothing is fetched
        here: if the list is empty, run `fxlens update` (or `fxlens ingest prices`) first."""
        pair = _pair(pair)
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
                    Candle.instrument == pair,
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
            instrument=pair,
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
        rows = conn.execute(
            select(NewsItem, NewsSentiment.label, NewsSentiment.score)
            .outerjoin(
                NewsSentiment,
                and_(NewsSentiment.news_id == NewsItem.id, NewsSentiment.model == SENTIMENT_MODEL),
            )
            .where(NewsItem.published_at_utc >= now - timedelta(hours=hours))
            .order_by(NewsItem.published_at_utc.desc(), NewsItem.id)
        )
        out = []
        for n, label, score in rows:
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
                    region=region(n.headline),
                    sentiment=label,
                    sentiment_score=_num(score),
                )
            )
            if len(out) >= limit:
                break
        return out

    @app.get("/api/events/{code}/paths", response_model=EventPaths)
    def paths(
        code: str,
        request: Request,
        conn: Conn,
        now: Now,
        limit: Annotated[int, Query(ge=1, le=24)] = 12,
        include: Annotated[int | None, Query(description="Also this occurrence id")] = None,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> EventPaths:
        """How the price moved minute by minute around the latest finished releases, in pips
        from the price before each one (spec section 31). `include` adds an older release at
        the end. Empty for an event outside the pair's currencies."""
        pair = _pair(pair)
        d = conn.get(EventDefinition, code)
        if d is None:
            raise HTTPException(404, f"Unknown event code {code!r}")
        inside = d.currency in PAIRS[pair]
        engine = request.app.state.engine
        found = event_paths(engine, code, pair, now, limit, include) if inside else []
        return EventPaths(
            code=code,
            pair=pair,
            first_minute=PATH_MINUTES.start,
            releases=[
                ReleasePath(
                    occurrence_id=r.occurrence_id,
                    release_at_utc=r.release_at,
                    moves=[_num(m) for m in r.moves],
                )
                for r in found
            ],
        )

    @app.get("/api/events/{code}/surprises", response_model=SurpriseStudy)
    def surprises(
        code: str,
        request: Request,
        conn: Conn,
        now: Now,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> SurpriseStudy:
        """The surprise study (spec section 32) over every stored release of the event. Only
        for the five events it was written for; any other has no groups."""
        pair = _pair(pair)
        if conn.get(EventDefinition, code) is None:
            raise HTTPException(404, f"Unknown event code {code!r}")
        if code not in STUDY_EVENTS:
            return SurpriseStudy(code=code, pair=pair, releases=0, no_surprise=0, groups=[])
        s, _ = run_study(request.app.state.engine, code, pair, now)
        return SurpriseStudy(
            code=code,
            pair=pair,
            releases=s.releases,
            no_surprise=s.no_surprise,
            groups=[
                SurpriseGroup(
                    name=g.name,
                    releases=g.releases,
                    right_t1=g.right_t1[0],
                    moved_t1=g.right_t1[1],
                    right_t60=g.right_t60[0],
                    moved_t60=g.right_t60[1],
                    trades=[
                        SurpriseTrades(exit=x, mean_net=_num(t.mean_net), t_score=_num(t.t_score))
                        for x, t in g.trades.items()
                    ],
                )
                for g in s.groups
            ],
        )

    @app.get("/api/events/{code}/expect", response_model=EventExpect)
    def expect(
        code: str,
        request: Request,
        conn: Conn,
        now: Now,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> EventExpect:
        """What every stored release says to expect from the next one, and whether each
        pattern holds up (spec section 35). No releases for an event outside the pair's
        currencies."""
        pair = _pair(pair)
        d = conn.get(EventDefinition, code)
        if d is None:
            raise HTTPException(404, f"Unknown event code {code!r}")
        r = run_expect(request.app.state.engine, code, pair, now)
        s = r.patterns.surprises

        def tally(t: Tally) -> ExpectTally:
            return ExpectTally(hits=t.hits, of=t.of, verdict=t.verdict)

        def size(x: Size | None) -> ExpectSize | None:
            return x and ExpectSize(releases=x.releases, typical=x.typical, most=x.most)

        return EventExpect(
            code=code,
            pair=pair,
            name=d.name,
            currency=d.currency,
            releases=r.patterns.releases,
            since=r.since,
            recent=size(r.recent),
            all_years=size(r.all_years),
            shared=r.shared,
            stands_out=tally(r.patterns.stands_out),
            up_t60=tally(r.patterns.up_t60),
            surprises=s
            and ExpectSurprises(
                beats=s.beats_up_t1[1],
                beats_up=s.beats_up_t1[0],
                misses=s.misses_down_t1[1],
                misses_down=s.misses_down_t1[0],
                right_t1=tally(s.right_t1),
                right_t60=tally(s.right_t60),
                bigger=s.bigger
                and ExpectBigger(
                    larger_from=s.bigger.larger_from,
                    after_smaller=_num(s.bigger.after_smaller),
                    after_larger=_num(s.bigger.after_larger),
                    verdict=s.bigger.verdict,
                ),
            ),
        )

    @app.get("/api/events/{code}/spread", response_model=EventSpread)
    def spread(
        code: str,
        request: Request,
        conn: Conn,
        now: Now,
        limit: Annotated[int, Query(ge=1, le=100)] = 24,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> EventSpread:
        """The bid/ask spread around the latest finished releases, from stored M1 candles
        (spec section 22). Empty for an event outside the pair's currencies."""
        pair = _pair(pair)
        d = conn.get(EventDefinition, code)
        if d is None:
            raise HTTPException(404, f"Unknown event code {code!r}")
        if d.currency not in PAIRS[pair]:
            result = None
        else:
            result = event_spreads(request.app.state.engine, code, pair, now, limit)
        s = result.summary if result else None
        return EventSpread(
            code=code,
            pair=pair,
            releases=s.releases if s else 0,
            normal=_num(s.normal) if s else None,
            peak=_num(s.peak) if s else None,
            back_to_normal=_num(s.back_to_normal) if s else None,
            not_back=s.not_back if s else 0,
            minutes=[
                SpreadMinute(
                    minute=m.minute,
                    median=_num(m.median),
                    widest=_num(m.widest),
                    releases=m.releases,
                )
                for m in (s.minutes if s else [])
            ],  # fmt: skip
            by_release=[
                SpreadRelease(
                    occurrence_id=e.occurrence_id,
                    release_at_utc=_utc(e.spread.release_at),
                    normal=_num(e.spread.normal),
                    at_release=_num(e.spread.at_release),
                    at_1=_num(e.spread.by_minute[1]),
                    at_5=_num(e.spread.by_minute[5]),
                    at_15=_num(e.spread.by_minute[15]),
                    peak=_num(e.spread.peak),
                    peak_minute=e.spread.peak_minute,
                    back_to_normal=e.spread.back_to_normal,
                )
                for e in (result.releases if result else [])
            ],
        )

    def _event_choices(conn, pair: str) -> list[EventChoice]:
        return [
            EventChoice(code=c, name=n, currency=ccy)
            for c, n, ccy in conn.execute(
                select(EventDefinition.code, EventDefinition.name, EventDefinition.currency)
                .where(
                    EventDefinition.currency.in_(PAIRS[pair]),
                    EventDefinition.code.in_(select(EventOccurrence.event_code)),
                )
                .order_by(EventDefinition.name)
            ).all()
        ]

    def _chosen_event(event: str | None, choices: list[EventChoice], pair: str) -> str | None:
        code = event.upper() if event else None
        if code is not None and code not in {c.code for c in choices}:
            raise HTTPException(404, f"No releases of {code!r} for {pair}")
        return code

    @app.get("/api/backtest", response_model=Backtest)
    def backtest(
        request: Request,
        conn: Conn,
        now: Now,
        event: Annotated[str | None, Query(description="Event code. Empty: all events.")] = None,
        entry: Annotated[int, Query(ge=MIN_ENTRY_MINUTES, le=MAX_EXIT_MINUTES - 1)] = 1,
        exit: Annotated[int, Query(ge=1, le=MAX_EXIT_MINUTES)] = 60,  # noqa: A002
        mode: Annotated[str, Query(pattern="^(follow|fade|buy_usd|sell_usd)$")] = "follow",
        min_move: Annotated[float, Query(ge=0, le=500)] = 5.0,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> Backtest:
        """Test one rule over past releases, after the real bid/ask spread (spec section 18).
        Computed on each request from stored candles; nothing is written."""
        pair = _pair(pair)
        try:
            rule = Rule(entry, exit, mode, Decimal(str(min_move)))  # type: ignore[arg-type]
        except ValueError as err:
            raise HTTPException(422, str(err)) from None
        choices = _event_choices(conn, pair)
        code = _chosen_event(event, choices, pair)
        result = run_backtest(request.app.state.engine, rule, pair, [code] if code else None, now)
        s = result.summary
        return Backtest(
            pair=pair,
            event=code,
            events=choices,
            rule=BacktestRule(entry=entry, exit=exit, mode=mode, min_move=float(rule.min_move)),
            trades=[
                BacktestTrade(
                    event_code=t.event_code,
                    release_at_utc=t.trade.release_at,
                    side=t.trade.side,
                    signal=_num(t.trade.signal),
                    entry_price=_num(t.trade.entry_price),
                    exit_price=_num(t.trade.exit_price),
                    gross=_num(t.trade.gross),
                    net=_num(t.trade.net),
                    skipped=t.trade.skipped,
                )
                for t in reversed(result.trades)  # newest first, like the history page
            ],
            summary=_summary_out(s),
            no_candles=result.no_candles,
        )

    @app.get("/api/backtest/grid", response_model=BacktestGrid)
    def backtest_grid(
        request: Request,
        conn: Conn,
        now: Now,
        entry: Annotated[list[int], Query(description="Entry minutes, one per row.")],
        exit: Annotated[list[int], Query(description="Exit minutes, one per column.")],  # noqa: A002
        event: Annotated[str | None, Query(description="Event code. Empty: all events.")] = None,
        mode: Annotated[str, Query(pattern="^(follow|fade|buy_usd|sell_usd)$")] = "follow",
        min_move: Annotated[float, Query(ge=0, le=500)] = 5.0,
        pair: PairQuery = DEFAULT_PAIR,
    ) -> BacktestGrid:
        """The same rule with every pair of the given entry and exit times (spec section 26).
        A cell whose entry is not before its exit, or is out of range, has no summary."""
        pair = _pair(pair)
        entries = sorted(set(entry))
        exits = sorted(set(exit))
        if len(entries) > GRID_MAX or len(exits) > GRID_MAX:
            raise HTTPException(422, f"At most {GRID_MAX} entry and {GRID_MAX} exit times")
        code = _chosen_event(event, _event_choices(conn, pair), pair)
        rules: list[Rule] = []
        cells: list[tuple[int, int, int | None]] = []  # entry, exit, index into rules
        for e in entries:
            for x in exits:
                try:
                    rules.append(Rule(e, x, mode, Decimal(str(min_move))))  # type: ignore[arg-type]
                except ValueError:
                    cells.append((e, x, None))
                    continue
                cells.append((e, x, len(rules) - 1))
        results = run_grid(request.app.state.engine, rules, pair, [code] if code else None, now)
        return BacktestGrid(
            pair=pair,
            event=code,
            mode=mode,
            min_move=0.0 if mode in FIXED_MODES else min_move,
            entries=entries,
            exits=exits,
            cells=[
                GridCell(
                    entry=e,
                    exit=x,
                    summary=None if i is None else _summary_out(results[i].summary),
                )
                for e, x, i in cells
            ],
        )

    def _rule_out(conn, r: SavedRule) -> PaperRuleOut:
        rows = conn.execute(
            select(*PaperTrade.__table__.c)
            .where(PaperTrade.rule_id == r.id)
            .order_by(PaperTrade.release_at_utc.desc())
        )
        trades = [
            PaperTradeOut(
                release_at_utc=_utc(t.release_at_utc),
                side=t.side,
                signal=_num(t.signal),
                entry_price=_num(t.entry_price),
                exit_price=_num(t.exit_price),
                gross=_num(t.gross),
                net=_num(t.net),
                skipped=t.skipped,
                message_sent_at=None if t.message_sent_at is None else _utc(t.message_sent_at),
            )
            for t in rows
        ]
        return PaperRuleOut(
            id=r.id,
            event_code=r.event_code,
            event_name=r.event_name,
            pair=r.pair,
            rule=BacktestRule(
                entry=r.rule.entry,
                exit=r.rule.exit,
                mode=r.rule.mode,
                min_move=float(r.rule.min_move),
            ),
            description=describe(r),
            created_at=r.created_at,
            stopped_at=r.stopped_at,
            summary=_summary_out(summarise_trades(trades_for(conn, r.id))),
            trades=trades,
        )

    @app.get("/api/paper", response_model=list[PaperRuleOut])
    def paper(conn: Conn) -> list[PaperRuleOut]:
        """Saved paper trading rules, the ones being watched first, newest first, each with
        its record and trades (spec section 23)."""
        rules = sorted(list_rules(conn), key=lambda r: (r.stopped_at is not None, -r.id))
        return [_rule_out(conn, r) for r in rules]

    @app.get("/api/paper/spikes", response_model=Spikes)
    def paper_spikes(conn: Conn) -> Spikes:
        """Pretend trades on Coinbase's USDC-GBP price spikes (spec section 39)."""
        record = load_record(conn)
        held = any(t.sold_at is None for t in record.trades)
        o = None if held else record.order
        return Spikes(
            since=SPIKES_START,
            stake=float(STAKE),
            checked_to=record.checked_to,
            order=o and SpikeOrder(set_at=o.set_at, normal=float(o.normal), price=float(o.price)),
            trades=[
                SpikeTradeOut(
                    bought_at=t.bought_at,
                    buy_price=float(t.buy_price),
                    target=float(t.target),
                    sold_at=t.sold_at,
                    sell_price=_num(t.sell_price),
                    reached=t.reached,
                    profit=_num(t.profit),
                )
                for t in reversed(record.trades)
            ],
        )

    @app.post("/api/paper/rules", response_model=PaperSaved)
    def paper_add(body: PaperRuleIn, request: Request, now: Now, response: Response) -> PaperSaved:
        """Save a rule for paper trading. Only releases from now on count. Answers 201 for a
        new rule, 200 with the existing one when the same rule is already watched."""
        pair = _pair(body.pair)
        try:
            rule = Rule(body.entry, body.exit, body.mode, Decimal(str(body.min_move)))  # type: ignore[arg-type]
        except ValueError as err:
            raise HTTPException(422, str(err)) from None
        try:
            saved, created = add_rule(request.app.state.engine, body.event, pair, rule, now)
        except ValueError as err:
            raise HTTPException(422, str(err)) from None
        response.status_code = 201 if created else 200
        with Session(request.app.state.engine) as conn:
            return PaperSaved(created=created, rule=_rule_out(conn, saved))

    @app.post("/api/paper/rules/{rule_id}/stop", response_model=PaperRuleOut)
    def paper_stop(rule_id: int, request: Request, now: Now) -> PaperRuleOut:
        """Stop watching a rule. Its trades are kept."""
        stopped = stop_rule(request.app.state.engine, rule_id, now)
        if stopped is None:
            raise HTTPException(404, f"No rule {rule_id}")
        with Session(request.app.state.engine) as conn:
            return _rule_out(conn, stopped)

    @app.delete("/api/paper/rules/{rule_id}", status_code=204)
    def paper_delete(rule_id: int, request: Request) -> Response:
        """Delete a stopped rule and its trades. 409 if the rule is still running."""
        try:
            deleted = delete_rule(request.app.state.engine, rule_id)
        except NotStopped as err:
            raise HTTPException(409, str(err)) from None
        if deleted is None:
            raise HTTPException(404, f"No rule {rule_id}")
        return Response(status_code=204)

    @app.get("/api/outlook", response_model=Outlook)
    def outlook(conn: Conn) -> Outlook:
        """This week's lean towards dollars or pounds, the live record of every call and the
        study's hit rates (spec section 37)."""
        rows = conn.scalars(select(OutlookCall).order_by(OutlookCall.week.desc())).all()
        return _outlook_out(rows)

    @app.get("/api/price-alerts", response_model=list[PriceAlertOut])
    def price_alerts(conn: Conn) -> list[PriceAlertOut]:
        """Price alerts, newest first (spec section 38)."""
        return [_alert_out(a) for a in list_alerts(conn)]  # type: ignore[arg-type]

    @app.post("/api/price-alerts", response_model=PriceAlertOut, status_code=201)
    def price_alert_add(body: PriceAlertIn, request: Request, now: Now) -> PriceAlertOut:
        """Save a price alert. Only prices from now on count."""
        try:
            rule = (
                Level(body.direction, body.price)
                if body.price is not None
                else Move(body.direction, body.percent, body.minutes)  # type: ignore[arg-type]
            )
            return _alert_out(add_alert(request.app.state.engine, body.market, rule, now))
        except ValueError as err:
            raise HTTPException(422, str(err)) from None

    @app.delete("/api/price-alerts/{alert_id}", status_code=204)
    def price_alert_delete(alert_id: int, request: Request) -> Response:
        if not delete_alert(request.app.state.engine, alert_id):
            raise HTTPException(404, f"No price alert {alert_id}")
        return Response(status_code=204)

    @app.get("/api/trades", response_model=TradesOut)
    def trades(conn: Conn) -> TradesOut:
        """Eddy's own Coinbase round trips from pounds to USDC and back (spec section 40)."""
        return _trades_out(conn)

    @app.post("/api/trades/import", response_model=TradesImported)
    def trades_import(body: TradesIn, request: Request, now: Now) -> TradesImported:
        """Store the USDC rows of one Coinbase export. The same rows again change nothing."""
        try:
            done = import_export(request.app.state.engine, body.text, now)
        except UnknownFile as err:
            raise HTTPException(422, str(err)) from None
        return TradesImported(added=done.added, known=done.known, unread=dict(done.unread))

    @app.delete("/api/trades", status_code=204)
    def trades_delete(request: Request) -> Response:
        """Delete every imported Coinbase trade."""
        delete_all(request.app.state.engine)
        return Response(status_code=204)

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


def _outlook_out(rows: Sequence[OutlookCall]) -> Outlook:
    """`rows` newest first."""
    calls = []
    for r in rows:
        first = lean.priced_from(_utc(r.decided_at))
        checks = []
        for weeks in lean.CHECKS:
            start, end = _num(r.price), _num(getattr(r, f"price_{weeks}w"))
            known = start is not None and end is not None
            checks.append(
                OutlookCheck(
                    weeks=weeks,
                    due=first + timedelta(weeks=weeks),
                    dollar=start / end - 1 if known else None,
                    right=lean.right(r.view, start, end),
                )
            )
        sides = {
            c: OutlookSide(
                month=getattr(r, f"{c}_month"),
                **{k: float(getattr(r, f"{c}_{k}")) for k in ("inflation", "jobless", "pull")},
            )
            for c in ("us", "uk")
        }
        calls.append(
            OutlookCallOut(
                week=r.week, decided_at=_utc(r.decided_at), view=r.view, checks=checks, **sides
            )
        )
    since = None
    if rows:
        same = list(takewhile(lambda r: r.view == rows[0].view, rows))
        since = same[-1].week
        newest = lean.HISTORY[-1]
        if len(same) == len(rows) and newest.view == rows[0].view:
            since = newest.start  # the record is younger than the call
    rates = []
    for i, h in enumerate(lean.STUDY):
        judged = [c.checks[i].right for c in calls if c.checks[i].right is not None]
        rates.append(OutlookHitRate(**asdict(h), live_right=sum(judged), live_of=len(judged)))
    history = [OutlookPast(**asdict(p)) for p in reversed(lean.HISTORY)]
    return Outlook(since=since, calls=calls, hit_rates=rates, history=history)


def _group_out(heading: str, name: str, g: Group) -> TradeGroup:
    return TradeGroup(
        heading=heading,
        name=name,
        trips=g.trips,
        won=g.won,
        profit=float(g.profit),
        percent=float(g.percent),
        held_hours=g.held.total_seconds() / 3600,
    )


def _trades_out(conn: Session) -> TradesOut:
    found = trade_record(conn)
    record, total = found.record, tally(found.record.trips)
    holding = None
    if record.open_usdc > 0:
        at, rate = found.last_rate or (None, None)
        holding = TradeHolding(
            usdc=float(record.open_usdc),
            paid=float(record.open_paid),
            worth=float(record.open_usdc / rate) if rate else None,
            priced_at=at,
        )
    return TradesOut(
        first=found.first,
        last=found.last,
        imported_at=found.imported_at,
        total=total and _group_out("", "All", total),
        fees=float(sum(t.fees for t in record.trips)),
        holding=holding,
        unmatched_usdc=float(record.unmatched_usdc),
        moved_out_usdc=float(record.moved_out),
        waiting=found.waiting,
        groups=[_group_out(*g) for g in found.groups],
        trips=[
            TradeTrip(
                opened=t.trip.opened,
                closed=t.trip.closed,
                held_hours=t.trip.held.total_seconds() / 3600,
                usdc=float(t.trip.usdc),
                paid=float(t.trip.paid),
                received=float(t.trip.received),
                fees=float(t.trip.fees),
                profit=float(t.trip.profit),
                percent=float(t.trip.percent),
                from_pound=_num(t.trip.from_pound),
                from_coinbase=_num(t.trip.from_coinbase),
                bought_near=t.bought_near,
                sold_near=t.sold_near,
            )
            for t in found.trips
        ],
    )


def _summary_out(s: Summary) -> BacktestSummary:
    return BacktestSummary(
        releases=s.releases,
        trades=s.trades,
        wins=s.wins,
        **{
            k: _num(getattr(s, k))
            for k in (
                "total_net",
                "mean_net",
                "median_net",
                "mean_gross",
                "mean_cost",
                "best",
                "worst",
                "t_score",
            )
        },
    )


def _alert_out(a: SavedAlert) -> PriceAlertOut:
    level = isinstance(a.rule, Level)
    return PriceAlertOut(
        id=a.id,
        market=a.market,
        direction=a.rule.direction,
        price=_num(a.rule.price) if level else None,
        percent=None if level else _num(a.rule.percent),
        minutes=None if level else a.rule.minutes,
        created_at=a.created_at,
        done=a.done,
        last_hit_at=a.last_hit_at,
        last_price=_num(a.last_price),
        last_sent_at=a.last_sent_at,
    )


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
