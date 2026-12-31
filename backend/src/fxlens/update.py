"""`fxlens update`: one command that brings everything up to date, in order.

1. calendar: snapshot this week's Forex Factory feed
2. news: latest Finnhub forex and general headlines
3. history: FRED releases for every US event that has a FRED series, from 40 days
   before the newest stored release (or from 2025 for an event with none yet)
4. prices: M1 candles around past releases that have none stored yet, for each pair
   in fxlens/pairs.py and the events in its currencies
5. reactions: compute metrics for every event with releases, for each pair. Releases over
   a week old that have theirs are left out of steps 4 and 5
6. sentiment: label new headlines with FinBERT, only if the optional install is there
7. paper: record paper trading results (spec section 23) from stored candles, without
   Telegram, for releases whose exit is more than 6 hours ago. The alerts job announces
   newer ones; this fills in results on a machine that does not run it (section 25)
8. outlook: store this week's "dollars or pounds" call once, and the prices after earlier
   ones (spec section 37)
9. spikes: work out the pretend trades on Coinbase's USDC-GBP price spikes (section 39),
   without Telegram, up to 6 hours ago. The alerts job does the newer ones
10. trade rates: GBP/USD at each imported Coinbase trade that has none yet (section 40)

A step that fails (no key, vendor down, rate limited) is reported and the next step
still runs. Each step that works is logged in ingest_runs under its own command name,
so /api/health shows it. Meant to be run by Windows Task Scheduler (scripts/), but it
is the same explicit command you can run by hand.
"""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from sqlalchemy import Engine, and_, func, select

from fxlens.compute_reactions import compute_reactions, settled_releases
from fxlens.config import find_seeds_dir
from fxlens.db.models import Candle, EventDefinition, EventOccurrence, ReactionMetric
from fxlens.db.runs import record_run
from fxlens.forecasts import compute_forecasts
from fxlens.ingest_calendar import TooSoon, ingest_calendar
from fxlens.ingest_history import SKIP_WHEN_SHARED, ingest_history
from fxlens.ingest_news import ingest_news
from fxlens.ingest_ons import ingest_ons
from fxlens.ingest_prices import event_windows, store_chunks
from fxlens.ingest_schedule import ingest_schedule
from fxlens.outlook import OutlookSources, ingest_outlook
from fxlens.pairs import PAIRS
from fxlens.paper import LATE, run_paper, stored_quotes
from fxlens.recent import RECENT_FROM
from fxlens.sentiment import Scorer, SentimentNotInstalled, compute_sentiment
from fxlens.sources.finnhub import FinnhubClient, FinnhubError
from fxlens.sources.forexfactory import FeedBlocked
from fxlens.sources.fred import FredClient
from fxlens.sources.oanda import CandleRequest, OandaClient
from fxlens.sources.ons import ONS_EVENTS, OnsClient
from fxlens.spikes import LATE as SPIKES_LATE
from fxlens.spikes import FetchMinutes, run_spikes
from fxlens.trades import add_market_rates

GRANULARITY = "M1"
HISTORY_START = RECENT_FROM.date()  # first fetch of an event goes back to here
HISTORY_OVERLAP = timedelta(days=40)  # later fetches start this long before the newest release
BEFORE, AFTER = timedelta(minutes=30), timedelta(minutes=120)  # same as `ingest prices`
EDGE_GAP = timedelta(minutes=5)  # same limit as the stale price rule in the metrics
# OANDA asks for at most 2 new connections a second and 100 requests a second on open
# ones (developer.oanda.com/rest-live-v20/best-practices). 4 threads keep one
# connection each, well inside both.
PRICE_WORKERS = 4


@dataclass(frozen=True)
class StepResult:
    step: str
    ok: bool
    message: str
    seconds: float = 0.0  # wall time of the step, shown by `fxlens update`


def needs_fetch(engine: Engine, req: CandleRequest) -> bool:
    """True if the window is not fully stored yet.

    That means no candles, incomplete candles, or candles that stop more than
    EDGE_GAP short of either end of the window. The edge check matters when two
    releases fall on the same day: an earlier window can hold some of the later
    one's candles, and a plain "any candles?" test would then skip the later window.
    A real gap at an edge just means one extra request on each run, which is cheap.
    """
    in_range = and_(
        Candle.instrument == req.instrument,
        Candle.granularity == req.granularity,
        Candle.ts_utc >= req.start,
        Candle.ts_utc < req.end,
    )
    with engine.connect() as conn:
        total, first, last = conn.execute(
            select(func.count(), func.min(Candle.ts_utc), func.max(Candle.ts_utc)).where(in_range)
        ).one()
        incomplete = conn.scalar(
            select(func.count()).select_from(Candle).where(in_range, Candle.complete.is_(False))
        )
    if total == 0 or incomplete > 0:
        return True
    first = (
        first if first.tzinfo else first.replace(tzinfo=req.start.tzinfo)
    )  # SQLite drops the zone
    last = last if last.tzinfo else last.replace(tzinfo=req.end.tzinfo)
    return first - req.start > EDGE_GAP or req.end - timedelta(minutes=1) - last > EDGE_GAP


def _event_codes(engine: Engine, fred_only: bool = False, pair: str | None = None) -> list[str]:
    """Events with stored releases (or with a FRED series), optionally only those in the
    currencies of `pair`."""
    with engine.connect() as conn:
        if fred_only:
            stmt = select(EventDefinition.code).where(EventDefinition.fred_series_id.is_not(None))
        else:
            stmt = (
                select(EventOccurrence.event_code)
                .join(EventDefinition, EventDefinition.code == EventOccurrence.event_code)
                .distinct()
            )
            if pair is not None:
                stmt = stmt.where(EventDefinition.currency.in_(PAIRS[pair]))
        return sorted(conn.scalars(stmt))


def _reaction_counts(engine: Engine, pair: str) -> list[tuple[str, int]]:
    """How many reactions are stored for each event."""
    with engine.connect() as conn:
        rows = conn.execute(
            select(EventOccurrence.event_code, func.count())
            .join(ReactionMetric, ReactionMetric.occurrence_id == EventOccurrence.id)
            .where(ReactionMetric.instrument == pair)
            .group_by(EventOccurrence.event_code)
            .order_by(EventOccurrence.event_code)
        )
        return [(code, n) for code, n in rows]


def history_start(engine: Engine, code: str) -> date:
    with engine.connect() as conn:
        newest = conn.scalar(
            select(func.max(EventOccurrence.release_at_utc)).where(
                EventOccurrence.event_code == code
            )
        )
    return (newest - HISTORY_OVERLAP).date() if newest else HISTORY_START


def run_update(
    engine: Engine,
    raw_dir: Path,
    now: datetime,
    fetch_calendar: Callable[[], str] | None,
    finnhub: FinnhubClient | None,
    fred: FredClient | None,
    oanda: OandaClient | None,
    sentiment: Callable[[], Scorer] | None = None,
    ons: OnsClient | None = None,
    outlook: OutlookSources | None = None,
    minutes: FetchMinutes | None = None,
) -> list[StepResult]:
    results: list[StepResult] = []
    started = time.monotonic()

    def add(step: str, ok: bool, message: str) -> None:
        nonlocal started
        results.append(StepResult(step, ok, message, round(time.monotonic() - started, 1)))
        started = time.monotonic()

    def done(step: str, command: str, message: str) -> None:
        add(step, True, message)
        record_run(engine, command, message, finished_at=now)

    def failed(step: str, message: str) -> None:
        add(step, False, message)

    # 1. calendar
    if fetch_calendar is None:
        failed("calendar", "skipped")
    else:
        try:
            r = ingest_calendar(engine, fetch_calendar, raw_dir, now=now)
            status = "new snapshot stored" if r.stored else "unchanged"
            done("calendar", "ingest calendar", f"{len(r.events)} events, {status}")
        except TooSoon as err:
            # Fetched minutes ago, so the data is fresh. Not a failure.
            add("calendar", True, f"skipped: {err}")
        except (FeedBlocked, requests.RequestException) as err:
            failed("calendar", str(err))

    # 2. news
    if finnhub is None:
        failed("news", "skipped: FINNHUB_API_KEY is not set")
    else:
        try:
            parts = []
            for category in ("forex", "general"):
                r = ingest_news(engine, finnhub, category, raw_dir, now=now)
                parts.append(f"{category} {r.new_rows} new")
            done("news", "ingest news", ", ".join(parts))
        except (FinnhubError, requests.RequestException) as err:
            failed("news", str(err))

    # 3. history
    if fred is None:
        failed("history", "skipped: FRED_API_KEY is not set")
    else:
        try:
            parts = []
            codes = _event_codes(engine, fred_only=True)
            for code in sorted(codes, key=lambda c: (c in SKIP_WHEN_SHARED, c)):
                since = history_start(engine, code)
                r = ingest_history(engine, fred, code, since, now.date(), raw_dir, find_seeds_dir())
                parts.append(f"{code} {r.rows_for_event}")
            done("history", "ingest history", "releases stored: " + ", ".join(parts))
        except (ValueError, requests.RequestException) as err:
            failed("history", str(err))

    # 3b. UK history from the ONS (no key needed)
    if ons is None:
        failed("uk history", "skipped")
    else:
        try:
            with engine.connect() as conn:
                known = set(conn.scalars(select(EventDefinition.code)))
            parts = []
            for code in ONS_EVENTS:
                if code not in known:  # a new event: added to the seeds after this database
                    parts.append(f"{code} skipped (run `fxlens seed`)")
                    continue
                r = ingest_ons(engine, ons, code, history_start(engine, code), now.date(), raw_dir)
                parts.append(f"{code} {r.total}")
            done("uk history", "ingest ons", "releases stored: " + ", ".join(parts))
        except (ValueError, KeyError, TypeError, requests.RequestException) as err:
            failed("uk history", f"{type(err).__name__}: {err}")

    # 3c. forecasts: after history, so releases FRED just added get theirs. Local only.
    r = compute_forecasts(engine)
    counts = f"{r.found} releases with a forecast, {r.updated} updated"
    done("forecasts", "compute forecasts", f"{counts}, {r.no_release} not stored yet")

    # 3d. dates of future releases, for This Week when the weekly calendar has run out
    try:
        counts = ingest_schedule(engine, fred, ons, now, find_seeds_dir())
        stored = "future releases stored: " + ", ".join(f"{c} {n}" for c, n in counts.items())
        # Every tracked event comes out monthly, so none in 60 days means a source has run dry.
        if empty := [c for c, n in counts.items() if n == 0]:
            failed("schedule", f"no dates for {', '.join(empty)} (see seeds/README.md); {stored}")
        else:
            done("schedule", "ingest schedule", stored)
    except (ValueError, KeyError, TypeError, requests.RequestException) as err:
        failed("schedule", f"{type(err).__name__}: {err}")

    # 4. prices, only for releases that are new or not settled yet
    skip = {pair: settled_releases(engine, pair, now) for pair in PAIRS}
    if oanda is None:
        failed("prices", "skipped: OANDA_API_TOKEN is not set")
    else:
        # Windows are fetched PRICE_WORKERS at a time (the wait is almost all network)
        # and stored from this thread. One window failing, after the client's own
        # retries, does not stop the others.
        todo = [
            (code, req)
            for pair in PAIRS
            for code in _event_codes(engine, pair=pair)
            for req in event_windows(
                engine, code, pair, GRANULARITY, BEFORE, AFTER, now, skip[pair][code]
            )
            if needs_fetch(engine, req)
        ]
        fetched, errors = 0, []
        with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
            jobs = {pool.submit(lambda r: list(oanda.fetch_range(r)), req): (code, req)
                    for code, req in todo}  # fmt: skip
            for job in as_completed(jobs):
                code, req = jobs[job]
                try:
                    store_chunks(engine, req, job.result(), raw_dir)
                    fetched += 1
                except requests.RequestException as err:
                    errors.append(f"{req.instrument} {code} {req.start:%Y-%m-%d}: {err}")
                    # Another release of that day can have left some of its candles here. A
                    # reaction from those would count as settled later on.
                    skip[req.instrument][code].add(req.start + BEFORE + timedelta(minutes=1))
        message = f"{fetched} release window(s) fetched"
        if errors:
            errors.sort()
            failed("prices", f"{message}, {len(errors)} failed (next run retries them). "
                   f"First: {errors[0]}")  # fmt: skip
        else:
            done("prices", "ingest prices", message)

    # 5. reactions
    per_pair = []
    for pair in PAIRS:
        for code in _event_codes(engine, pair=pair):
            compute_reactions(engine, code, pair, now, skip[pair][code])
        if parts := [f"{code} {n}" for code, n in _reaction_counts(engine, pair)]:
            per_pair.append(f"{pair}: " + ", ".join(parts))
    done("reactions", "compute reactions", "; ".join(per_pair) or "nothing to compute")

    # 6. sentiment (optional install, so a missing model is a skip, not a failure)
    try:
        if sentiment is None:
            raise SentimentNotInstalled("not set up")
        r = compute_sentiment(engine, sentiment(), now)
        counts = ", ".join(f"{n} {label}" for label, n in r.counts.items())
        done("sentiment", "compute sentiment", f"{r.scored} headlines scored ({counts})")
    except SentimentNotInstalled:
        add("sentiment", True, "skipped: optional install not present")
    except Exception as err:  # the model can fail in many ways; report it, keep the rest
        failed("sentiment", f"{type(err).__name__}: {err}")

    # 7. paper trading results, quietly (the alerts job sends the messages)
    try:
        recorded = run_paper(engine, None, stored_quotes(engine), now, min_age=LATE)
        done("paper", "paper trading", f"{len(recorded)} release(s) recorded")
    except Exception as err:  # never let one rule stop the update
        failed("paper", f"{type(err).__name__}: {err}")

    # 8. the week's dollars or pounds call
    if outlook is None:
        failed("outlook", "skipped")
    else:
        try:
            done("outlook", "ingest outlook", ingest_outlook(engine, outlook, now))
        except (ValueError, KeyError, TypeError, requests.RequestException) as err:
            failed("outlook", f"{type(err).__name__}: {err}")

    # 9. pretend trades on USDC-GBP price spikes, quietly (the alerts job sends the messages)
    if minutes is None:
        failed("spikes", "skipped")
    else:
        try:
            run_spikes(engine, None, minutes, now, min_age=SPIKES_LATE)
            done("spikes", "spike trades", "worked out up to 6 hours ago")
        except (ValueError, KeyError, TypeError, requests.RequestException) as err:
            failed("spikes", f"{type(err).__name__}: {err}")

    # 10. the market's rate at Eddy's own trades. No figures in the message, not even how many
    # trades: the log of the hosted update is public, like the repo.
    if oanda is not None:
        try:
            _, left = add_market_rates(engine, oanda, now)
            done("trade rates", "trade rates", "more next time" if left else "up to date")
        except (requests.RequestException, KeyError) as err:
            failed("trade rates", type(err).__name__)

    summary = "; ".join(f"{r.step} {'ok' if r.ok else 'FAILED'}" for r in results)
    record_run(engine, "update", summary, finished_at=now)
    return results
