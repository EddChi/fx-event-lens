"""Command line entry point: `fxlens ...`. Every data change is an explicit command."""

import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import requests
import typer
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from fxlens.alerts import check, refresh_calendar_if_stale
from fxlens.backtest import run_backtest
from fxlens.compute_reactions import compute_reactions
from fxlens.config import (
    find_repo_root,
    find_seeds_dir,
    load_finance_calendar_api_key,
    load_finnhub_api_key,
    load_fred_api_key,
    load_oanda_settings,
    load_settings,
    load_site_url,
    load_telegram_settings,
    raw_data_dir,
)
from fxlens.db.models import EventDefinition
from fxlens.db.runs import record_run
from fxlens.db.session import make_engine
from fxlens.debrief import prepare_release
from fxlens.domain.backtest import MAX_EXIT_MINUTES, MIN_ENTRY_MINUTES, Rule, minute_label
from fxlens.domain.backtest import summarise as summarise_trades
from fxlens.domain.expect import Tally
from fxlens.expect import run_expect
from fxlens.forecasts import compute_forecasts
from fxlens.indicators import collect as collect_indicators
from fxlens.indicators import folder as indicators_folder
from fxlens.indicators import load as load_indicators
from fxlens.indicators import report as indicators_report
from fxlens.ingest_calendar import TooSoon, ingest_calendar
from fxlens.ingest_consensus import ingest_consensus
from fxlens.ingest_history import ingest_history
from fxlens.ingest_news import ingest_news
from fxlens.ingest_ons import ingest_ons
from fxlens.ingest_prices import event_windows, ingest_range
from fxlens.outlook import OutlookSources, ingest_outlook
from fxlens.pairs import PAIRS
from fxlens.paper import (
    NotStopped,
    add_rule,
    delete_rule,
    describe,
    export_rules,
    import_rules,
    list_rules,
    oanda_quotes,
    run_paper,
    stop_rule,
    stored_quotes,
    trades_for,
)
from fxlens.price_alerts import market_minutes, run_price_alerts
from fxlens.round_trip import collect_dates, collect_prices, load_bars, load_releases, open_dates
from fxlens.round_trip import folder as round_trip_folder
from fxlens.round_trip import report as round_trip_report
from fxlens.seed import run_seed
from fxlens.sentiment import SentimentNotInstalled, compute_sentiment, finbert_scorer
from fxlens.sources.coinbase import CoinbaseClient
from fxlens.sources.financecalendar import (
    CONSENSUS_SERIES,
    FinanceCalendarClient,
    FinanceCalendarError,
)
from fxlens.sources.finnhub import CATEGORIES, FinnhubClient, FinnhubError
from fxlens.sources.forexfactory import FeedBlocked, fetch_this_week
from fxlens.sources.fred import FredClient
from fxlens.sources.oanda import GRANULARITY_SECONDS, CandleRequest, OandaClient
from fxlens.sources.ons import ONS_EVENTS, OnsClient
from fxlens.sources.telegram import TelegramClient, TelegramError
from fxlens.spikes import run_spikes
from fxlens.summaries import oanda_bars, summarise
from fxlens.surprise_study import STUDY_EVENTS, run_study
from fxlens.timed_alerts import COMMAND as TIMED_ALERTS
from fxlens.timed_alerts import last_run
from fxlens.update import run_update

UK = ZoneInfo("Europe/London")


class _App(typer.Typer):
    """The CLI, with a short message instead of a long traceback when the database is down."""

    def __call__(self, *args, **kwargs):
        try:
            return super().__call__(*args, **kwargs)
        except OperationalError as err:
            first = str(err.orig or err).strip().splitlines()[0]
            typer.echo(f"Cannot reach the database: {first}", err=True)
            typer.echo(
                "Is it running? Start it from the repo root with: docker compose up -d --wait",
                err=True,
            )
            raise SystemExit(1) from None


app = _App(help="FX Event Lens command line.", no_args_is_help=True)
ingest_app = typer.Typer(help="Fetch data from vendors into the database.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
compute_app = typer.Typer(help="Compute results from stored data.", no_args_is_help=True)
app.add_typer(compute_app, name="compute")
study_app = typer.Typer(help="Answer one question from stored data.", no_args_is_help=True)
app.add_typer(study_app, name="study")


def _done(engine, command: str, summary: str) -> None:
    """Log a successful run for /api/health."""
    record_run(engine, command, summary, finished_at=datetime.now(UTC))


@app.callback()
def main() -> None:
    """FX Event Lens command line."""


@app.command()
def seed(
    seeds_dir: Annotated[
        Path | None,
        typer.Option(help="Folder with the seed CSVs. Default: the repo's seeds/ folder."),
    ] = None,
) -> None:
    """Load the event definitions and the release dates kept by hand in seeds/."""
    folder = seeds_dir or find_seeds_dir()
    engine = make_engine(load_settings().database_url)
    result = run_seed(engine, folder)
    typer.echo(f"Seeded from {folder}")
    typer.echo(f"event_definitions: {result.event_definitions} rows")
    typer.echo(f"event_occurrences: {result.event_occurrences} rows")
    _done(
        engine,
        "seed",
        f"{result.event_definitions} definitions, {result.event_occurrences} occurrences",
    )


def parse_utc(value: str) -> datetime:
    """Parse an ISO time and require it to be UTC, e.g. 2026-12-10T13:00Z."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as err:
        raise typer.BadParameter(f"{value!r} is not an ISO time, e.g. 2026-12-10T13:00Z") from err
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise typer.BadParameter(f"{value!r} must be in UTC, e.g. 2026-12-10T13:00Z")
    return parsed.astimezone(UTC)


@ingest_app.command("prices")
def ingest_prices(
    start: Annotated[
        str | None, typer.Option("--from", help="Range start in UTC, e.g. 2026-12-10T13:00Z.")
    ] = None,
    end: Annotated[str | None, typer.Option("--to", help="Range end in UTC (exclusive).")] = None,
    event: Annotated[
        str | None,
        typer.Option(help="Event code, e.g. US_FOMC. Fetches a window around each past release."),
    ] = None,
    before: Annotated[int, typer.Option(help="Minutes before each release.")] = 30,
    after: Annotated[int, typer.Option(help="Minutes after each release.")] = 120,
    instrument: Annotated[str, typer.Option(help="OANDA instrument.")] = "GBP_USD",
    granularity: Annotated[str, typer.Option(help="Candle size: S5, M1 or M5.")] = "M1",
) -> None:
    """Fetch OANDA candles for a time range, or around every past release of an event."""
    if granularity not in GRANULARITY_SECONDS:
        raise typer.BadParameter(f"granularity must be one of {sorted(GRANULARITY_SECONDS)}")
    if event and (start or end):
        raise typer.BadParameter("Give either --event, or --from and --to, not both.")
    if not event and not (start and end):
        raise typer.BadParameter("Give either --event, or both --from and --to.")

    engine = make_engine(load_settings().database_url)

    if event:
        requests = event_windows(
            engine,
            event,
            instrument,
            granularity,
            timedelta(minutes=before),
            timedelta(minutes=after),
            now=datetime.now(UTC),
        )
        if not requests:
            typer.echo(f"No past releases of {event} in the database. Run `fxlens seed` first?")
            raise typer.Exit(1)
    else:
        requests = [CandleRequest(instrument, granularity, parse_utc(start), parse_utc(end))]

    oanda = load_oanda_settings()
    client = OandaClient(oanda.api_url, oanda.api_token)
    raw_dir = raw_data_dir()
    received = 0
    for req in requests:
        result = ingest_range(engine, client, req, raw_dir)
        received += result.candles_received
        typer.echo(
            f"{req.instrument} {req.granularity} {req.start:%Y-%m-%d %H:%M} to "
            f"{req.end:%Y-%m-%d %H:%M} UTC: {result.candles_received} candles received, "
            f"{result.rows_in_range} rows stored ({result.requests} request(s))"
        )
    target = f"--event {event}" if event else f"--from {start} --to {end}"
    _done(
        engine,
        "ingest prices",
        f"{target}: {len(requests)} range(s), {received} candles received",
    )


@ingest_app.command("history")
def ingest_history_cmd(
    event: Annotated[str, typer.Option(help="US event code, e.g. US_CPI.")],
    since: Annotated[
        str, typer.Option(help="First release date to fetch, e.g. 2025-01-01.")
    ] = "2025-01-01",
    until: Annotated[
        str | None, typer.Option(help="Last release date to fetch. Default: today (UTC).")
    ] = None,
) -> None:
    """Fetch past release dates and first-print actuals for a US event from FRED."""
    try:
        start = date.fromisoformat(since)
        end = date.fromisoformat(until) if until else datetime.now(UTC).date()
    except ValueError as err:
        raise typer.BadParameter("Dates must look like 2025-01-01.") from err
    if end < start:
        raise typer.BadParameter("--until must be on or after --since.")

    engine = make_engine(load_settings().database_url)
    client = FredClient(load_fred_api_key())
    try:
        result = ingest_history(engine, client, event, start, end, raw_data_dir(), find_seeds_dir())
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(1) from err
    summary = (
        f"{event} {start} to {end}: {result.release_dates} FRED release dates, "
        f"{result.new_period_releases} with a new period stored, "
        f"{result.rows_for_event} {event} rows in total"
    )
    typer.echo(summary)
    _done(engine, "ingest history", summary)


@ingest_app.command("ons")
def ingest_ons_cmd(
    event: Annotated[str, typer.Option(help=f"UK event code: {', '.join(ONS_EVENTS)}.")],
    since: Annotated[str, typer.Option(help="First release day, e.g. 2025-01-01.")] = "2025-01-01",
) -> None:
    """Fetch past UK release times and figures from the ONS (no key needed)."""
    try:
        start = date.fromisoformat(since)
    except ValueError as err:
        raise typer.BadParameter("Dates must look like 2025-01-01.") from err
    engine = make_engine(load_settings().database_url)
    end = datetime.now(UTC).date()
    try:
        r = ingest_ons(engine, OnsClient(), event, start, end, raw_data_dir())
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(1) from err
    summary = (
        f"{event} {start} to {end}: {r.releases} ONS releases, {r.added} added, "
        f"{r.filled} filled, {r.total} {event} rows in total"
    )
    typer.echo(summary)
    _done(engine, "ingest ons", summary)


@ingest_app.command("round-trip")
def ingest_round_trip_cmd() -> None:
    """Collect what `study round-trip` needs in data/round-trip/: release dates since 2017
    and every 5 minute GBP/USD candle. The app's database is not touched."""
    where = round_trip_folder(find_repo_root())
    oanda = load_oanda_settings()
    now = datetime.now(UTC)
    typer.echo("Release dates from the seeds, FRED and the ONS...")
    counts = collect_dates(
        where, find_seeds_dir(), FredClient(load_fred_api_key()), OnsClient(), now.date()
    )
    typer.echo("  " + ", ".join(f"{code} {n}" for code, n in counts.items()))
    typer.echo("Prices from OANDA...")
    collect_prices(where, OandaClient(oanda.api_url, oanda.api_token), now, typer.echo)
    typer.echo("Done. Now run: fxlens study round-trip")


@ingest_app.command("indicators")
def ingest_indicators_cmd() -> None:
    """Collect what `study indicators` needs in data/indicators/: public figures from the Bank
    of England, FRED, the ONS and the CFTC. No keys, and the app's database is not touched."""
    files = collect_indicators(indicators_folder(find_repo_root()), datetime.now(UTC).date())
    typer.echo(f"Saved {', '.join(files)}. Now run: fxlens study indicators")


@ingest_app.command("outlook")
def ingest_outlook_cmd() -> None:
    """Store this week's "dollars or pounds" call, once, and the prices after earlier ones."""
    engine = make_engine(load_settings().database_url)
    summary = ingest_outlook(engine, OutlookSources(), datetime.now(UTC))
    typer.echo(summary)
    _done(engine, "ingest outlook", summary)


@ingest_app.command("consensus")
def ingest_consensus_cmd(
    event: Annotated[
        list[str] | None,
        typer.Option(help="US event code. Repeat for several. Default: every one it covers."),
    ] = None,
) -> None:
    """Fill in past forecasts of stored US releases, and the survey results (paid plan)."""
    engine = make_engine(load_settings().database_url)
    client = FinanceCalendarClient(load_finance_calendar_api_key())
    filled = []
    for code in event or CONSENSUS_SERIES:
        try:
            r = ingest_consensus(engine, client, code, raw_data_dir())
        except (ValueError, FinanceCalendarError) as err:
            typer.echo(f"{code}: {err}")
            raise typer.Exit(1) from err
        typer.echo(
            f"{code}: {r.received} past forecasts from {r.first} to {r.last}. {r.filled} filled "
            f"in, {r.kept} already had one, {r.not_stored} for releases not stored."
            + (f" {r.actuals} results filled in." if CONSENSUS_SERIES[code].keep_actual else "")
        )
        checks = (
            (f"{len(r.kept_different)} differ from the forecast we had", r.kept_different),
            (f"{len(r.other_time)} came out at another time, left empty", r.other_time),
            (f"{len(r.other_actual)} of {r.compared} results differ from ours", r.other_actual),
        )
        for text, items in checks:
            typer.echo(f"  {text}{': ' + '; '.join(items[:20]) if items else '.'}")
        filled.append(f"{code} {r.filled}")
    _done(engine, "ingest consensus", "forecasts filled in: " + ", ".join(filled))


@ingest_app.command("calendar")
def ingest_calendar_cmd(
    force: Annotated[
        bool, typer.Option(help="Fetch even if the last fetch was under 5 minutes ago.")
    ] = False,
    currencies: Annotated[
        str, typer.Option(help="Comma separated currencies to list after the fetch.")
    ] = "USD,GBP",
) -> None:
    """Snapshot this week's Forex Factory calendar (forecast and previous, no actuals)."""
    engine = make_engine(load_settings().database_url)
    try:
        result = ingest_calendar(engine, fetch_this_week, raw_data_dir(), now=datetime.now(UTC))
    except (TooSoon, FeedBlocked) as err:
        typer.echo(str(err))
        raise typer.Exit(1) from err

    wanted = {c.strip().upper() for c in currencies.split(",") if c.strip()}
    shown = [e for e in result.events if e.impact == "High" and e.currency in wanted]
    status = "stored as a new snapshot" if result.stored else "unchanged, not stored again"
    summary = (
        f"Forex Factory this week: {len(result.events)} events, {status} "
        f"({result.snapshot_count} snapshots in total)"
    )
    typer.echo(summary)
    _done(engine, "ingest calendar", summary)
    typer.echo(f"High impact {', '.join(sorted(wanted))} events (UK time):")
    for e in shown:
        when = f"{e.at_utc.astimezone(UK):%a %d %b %H:%M}" if e.at_utc else "time unknown"
        typer.echo(
            f"  {when}  {e.currency}  {e.title}  "
            f"forecast {e.forecast or '-'}  previous {e.previous or '-'}"
        )


@ingest_app.command("news")
def ingest_news_cmd(
    categories: Annotated[
        str,
        typer.Option(
            "--category", help=f"Comma separated Finnhub categories: {', '.join(CATEGORIES)}."
        ),
    ] = "forex,general",
) -> None:
    """Fetch the latest Finnhub headlines into news_items."""
    wanted = [c.strip() for c in categories.split(",") if c.strip()]
    unknown = [c for c in wanted if c not in CATEGORIES]
    if not wanted or unknown:
        raise typer.BadParameter(f"category must be one of {', '.join(CATEGORIES)}")
    engine = make_engine(load_settings().database_url)
    client = FinnhubClient(load_finnhub_api_key())
    lines = []
    for category in wanted:
        try:
            result = ingest_news(engine, client, category, raw_data_dir(), now=datetime.now(UTC))
        except FinnhubError as err:
            typer.echo(str(err))
            raise typer.Exit(1) from err
        lines.append(
            f"Finnhub {category} news: {result.received} items received, "
            f"{result.new_rows} new, {result.total_rows} news rows in total"
        )
        typer.echo(lines[-1])
    _done(engine, "ingest news", "; ".join(lines))


def _fmt(value) -> str:
    return "-" if value is None else f"{value:+.1f}"


@compute_app.command("reactions")
def compute_reactions_cmd(
    event: Annotated[str, typer.Option(help="Event code, e.g. US_CPI.")],
    instrument: Annotated[str, typer.Option(help="OANDA instrument.")] = "GBP_USD",
) -> None:
    """Compute pip moves around every past release of an event from stored M1 candles."""
    engine = make_engine(load_settings().database_url)
    results = compute_reactions(engine, event, instrument, now=datetime.now(UTC))
    if not results:
        typer.echo(f"No finished releases of {event} in the database. Run `fxlens seed` first?")
        raise typer.Exit(1)
    stored = [r for r in results if r.reaction]
    summary = f"{event} {instrument}: {len(stored)} releases computed"
    typer.echo(f"{summary} (pips, UK time)")
    typer.echo("  release            B        t1     t5    t15    t60     up   down  range")
    for r in results:
        when = f"{r.release_at_utc.astimezone(UK):%Y-%m-%d %H:%M}"
        if r.reaction is None:
            typer.echo(f"  {when}  no candles, run `fxlens ingest prices --event {event}`")
            continue
        x = r.reaction
        base = "-" if x.baseline is None else f"{x.baseline:.5f}"
        cols = [x.pips_t1, x.pips_t5, x.pips_t15, x.pips_t60, x.max_up_60, x.max_down_60]
        line = f"  {when}  {base}" + "".join(f"{_fmt(v):>7}" for v in cols)
        line += f"{'-' if x.range_60 is None else f'{x.range_60:.1f}':>7}"
        if x.null_reason:
            line += f"  ({x.null_reason})"
        typer.echo(line)
    _done(engine, "compute reactions", summary)


@compute_app.command("forecasts")
def compute_forecasts_cmd() -> None:
    """Copy forecasts from stored Forex Factory snapshots onto past and coming releases.

    Uses each event's headline line and the newest snapshot fetched before the release.
    Reads only the database, so it is safe to run any time. `fxlens update` runs it too.
    """
    engine = make_engine(load_settings().database_url)
    r = compute_forecasts(engine)
    summary = f"{r.found} releases with a forecast, {r.updated} updated"
    typer.echo(
        f"{summary}, {r.no_release} for releases not in the database (US ones are added once "
        "FRED has them; UK data releases are not stored yet, but the snapshots are kept)"
    )
    _done(engine, "compute forecasts", summary)


@compute_app.command("sentiment")
def compute_sentiment_cmd(
    rescore: Annotated[
        bool, typer.Option(help="Score every headline again, not only new ones.")
    ] = False,
) -> None:
    """Label stored headlines positive, negative or neutral with FinBERT.

    Needs the optional install: pip install -e ".[sentiment]". The first run downloads the
    model (about 440 MB).
    """
    engine = make_engine(load_settings().database_url)
    try:
        scorer = finbert_scorer()
    except SentimentNotInstalled as err:
        typer.echo(str(err))
        raise typer.Exit(2) from None
    result = compute_sentiment(engine, scorer, datetime.now(UTC), rescore=rescore)
    counts = ", ".join(f"{n} {label}" for label, n in result.counts.items())
    summary = f"{result.scored} headlines scored ({counts})"
    typer.echo(summary)
    _done(engine, "compute sentiment", summary)


@app.command()
def backtest(
    event: Annotated[
        list[str] | None,
        typer.Option(
            help="Event code, e.g. US_CPI. Repeat for several. Default: all events "
            "in the pair's currencies."
        ),
    ] = None,
    entry: Annotated[
        int,
        typer.Option(
            min=MIN_ENTRY_MINUTES,
            max=MAX_EXIT_MINUTES - 1,
            help="Minutes after the release to enter. buy_usd and sell_usd can also enter "
            "before it (negative, down to -20).",
        ),
    ] = 1,
    exit_: Annotated[
        int,
        typer.Option(
            "--exit", min=2, max=MAX_EXIT_MINUTES, help="Minutes after the release to exit."
        ),
    ] = 60,
    mode: Annotated[
        str,
        typer.Option(
            help="follow: trade in the direction of the move at entry. fade: against it. "
            "buy_usd or sell_usd: always that way, whatever the move (min-move is not used)."
        ),
    ] = "follow",
    min_move: Annotated[
        float,
        typer.Option(min=0, help="Only trade if the move at entry is at least this many pips."),
    ] = 5.0,
    pair: Annotated[str, typer.Option(help="GBP_USD or EUR_USD.")] = "GBP_USD",
) -> None:
    """Test a simple rule over past releases, paying the real bid/ask spread.

    Reads stored candles only. Results are in pips per trade, not money, and do not
    include slippage beyond the candle close or any delay before an order fills.
    """
    try:
        rule = Rule(entry, exit_, mode, Decimal(str(min_move)))  # type: ignore[arg-type]
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(2) from None
    engine = make_engine(load_settings().database_url)
    try:
        result = run_backtest(engine, rule, pair, event, now=datetime.now(UTC))
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(2) from None
    s = result.summary
    which = ", ".join(event) if event else f"all {pair} events"
    if rule.fixed:
        how = f"{'buy' if mode == 'buy_usd' else 'sell'} USD at {minute_label(entry)}"
    else:
        how = f"{mode} the move at T+{entry} if at least {float(rule.min_move):g} pips"
    typer.echo(f"{which}: {how}, exit at T+{exit_}. Pips per trade, after the spread. UK time.")
    typer.echo("  release           event        side    signal    gross      net")
    for et in result.trades:
        t = et.trade
        when = f"{t.release_at.astimezone(UK):%Y-%m-%d %H:%M}"
        if t.side is None:
            typer.echo(f"  {when}  {et.event_code:<11}  no trade ({t.skipped})")
            continue
        typer.echo(
            f"  {when}  {et.event_code:<11}  {t.side:<5}  {_fmt(t.signal):>7}  "
            f"{_fmt(t.gross):>7}  {_fmt(t.net):>7}"
        )
    if result.no_candles:
        typer.echo(f"  {result.no_candles} releases have no stored candles: run `fxlens update`.")
    if s.trades == 0:
        typer.echo("No trades.")
        return
    typer.echo(
        f"{s.trades} trades from {s.releases} releases, {s.wins} won "
        f"({round(100 * s.wins / s.trades)}%). Net total {_fmt(s.total_net)}, "
        f"average {_fmt(s.mean_net)}, median {_fmt(s.median_net)}, "
        f"best {_fmt(s.best)}, worst {_fmt(s.worst)}."
    )
    typer.echo(
        f"Before costs the average was {_fmt(s.mean_gross)}; the spread cost "
        f"{s.mean_cost:.1f} pips a trade on average."
    )
    if s.t_score is not None:
        if abs(s.t_score) < 2:
            typer.echo(f"t-score {s.t_score}: could well be luck (rough rule: needs about 2).")
        else:
            typer.echo(
                f"t-score {s.t_score}: less likely to be luck alone, but check nearby "
                "settings and newer releases."
            )


@study_app.command("surprises")
def study_surprises_cmd(
    event: Annotated[
        list[str] | None,
        typer.Option(help="US event code. Repeat for several. Default: every one with forecasts."),
    ] = None,
    pair: Annotated[str, typer.Option(help="GBP_USD or EUR_USD.")] = "GBP_USD",
) -> None:
    """Does the actual against the forecast move the pair, and does the move carry on?

    Trades buy the dollar 1 minute after a figure above forecast and sell it after one
    below, and pay the spread. Reads stored data only.
    """
    engine = make_engine(load_settings().database_url)
    for code in event or STUDY_EVENTS:
        s, no_prices = run_study(engine, code, pair, now=datetime.now(UTC))
        typer.echo(
            f"{code}, {pair}: {s.releases} releases with a forecast and prices, "
            f"{s.no_surprise} of them exactly as forecast, {no_prices} left out without prices."
        )
        if not s.groups:
            continue
        typer.echo(
            f"  Link between surprise and move (0 none, 1 perfect): {s.corr_t1} after 1 min, "
            f"{s.corr_t60} after 60 min. A large surprise is {float(s.big):g} or more."
        )
        typer.echo(f"  {'':<34}{'went the expected way':>26}{'pips after the spread':>44}")
        typer.echo(
            f"  {'':<29}{'n':>5}{'1 min':>13}{'60 min':>13}"
            f"{'T+1 to T+15 (t)':>22}{'T+1 to T+60 (t)':>22}"
        )
        for g in s.groups:
            way = "".join(f"{f'{a} of {b}':>13}" for a, b in (g.right_t1, g.right_t60))
            nets = "".join(f"{f'{_fmt(t.mean_net)} ({t.t_score})':>22}" for t in g.trades.values())
            typer.echo(f"  {g.name:<29}{g.releases:>5}{way}{nets}")
    typer.echo(
        "t is the t-score: under about 2 could well be luck. Many figures are shown at once, "
        "so one above 2 on its own proves little."
    )


@study_app.command("round-trip")
def study_round_trip_cmd() -> None:
    """Pounds into USDC around a release and back at +0.5%: does it pay? (spec section 36)

    Reads what `ingest round-trip` collected. The answer is also saved in
    data/round-trip/result.txt.
    """
    where = round_trip_folder(find_repo_root())
    if not list((where / "prices").glob("*.csv")):
        typer.echo("No prices yet. Run `fxlens ingest round-trip` first.")
        raise typer.Exit(1)
    releases = load_releases(open_dates(where), datetime.now(UTC))
    lines = []
    for line in round_trip_report(load_bars(where), releases):
        typer.echo(line)
        lines.append(line)
    (where / "result.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    typer.echo("\nSaved in data/round-trip/result.txt")


@study_app.command("indicators")
def study_indicators_cmd() -> None:
    """Do rates, inflation, trend or funds say where GBP/USD goes next? (spec section 37)

    Reads what `ingest indicators` collected. The answer is also saved in
    data/indicators/result.txt.
    """
    where = indicators_folder(find_repo_root())
    if not (where / "cftc.json").exists():
        typer.echo("No figures yet. Run `fxlens ingest indicators` first.")
        raise typer.Exit(1)
    lines = []
    for line in indicators_report(load_indicators(where)):
        typer.echo(line)
        lines.append(line)
    (where / "result.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    typer.echo("\nSaved in data/indicators/result.txt")


@study_app.command("expect")
def study_expect_cmd(
    event: Annotated[
        list[str] | None, typer.Option(help="Event code. Repeat for several. Default: all.")
    ] = None,
    pair: Annotated[str, typer.Option(help="GBP_USD or EUR_USD.")] = "GBP_USD",
) -> None:
    """What past releases say to expect, as on This Week, for every event side by side.

    A pattern "holds" with 30 releases or more, a chance under 1% of being luck, and the
    same in the older and the newer half (spec section 35). Reads stored data only.
    """
    engine = make_engine(load_settings().database_url)
    with engine.connect() as conn:
        codes = (
            event
            or conn.scalars(
                select(EventDefinition.code)
                .where(EventDefinition.currency.in_(PAIRS[pair]))
                .order_by(EventDefinition.code)
            ).all()
        )

    def show(label: str, t: Tally) -> None:
        chance = "" if t.chance is None else f", chance of luck {t.chance:.1%}"
        typer.echo(f"  {label:<44}{t.hits:>4} of {t.of:<4} {t.verdict}{chance}")

    for code in codes:
        r = run_expect(engine, code, pair, datetime.now(UTC))
        p = r.patterns
        since = "none" if r.since is None else f"{r.since:%b %Y}"
        typer.echo(f"{code}, {pair}: {p.releases} releases since {since}")
        for label, s in (("since 2025", r.recent), ("every year", r.all_years)):
            if s:
                typer.echo(
                    f"  60 min move, {label}: typical {s.typical}, 8 in 10 within {s.most} "
                    f"({s.releases} releases)"
                )
        show("half hour after moved more than before", p.stands_out)
        show("currency up after 60 min", p.up_t60)
        if p.surprises is None:
            continue
        show("went the surprise's way after 1 min", p.surprises.right_t1)
        show("went the surprise's way after 60 min", p.surprises.right_t60)
        if b := p.surprises.bigger:
            typer.echo(
                f"  bigger surprise, bigger move: {b.after_smaller} pips below a surprise of "
                f"{float(b.larger_from):g}, {b.after_larger} from there, link {b.link}, "
                f"{b.verdict}"
            )


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
    reload: Annotated[bool, typer.Option(help="Restart when the code changes.")] = False,
) -> None:
    """Run the read-only API. Docs at http://127.0.0.1:8000/docs."""
    import uvicorn

    uvicorn.run("fxlens.api.app:app", host=host, port=port, reload=reload)


def _optional(make):
    """Build a vendor client, or None if its key is missing from .env."""
    try:
        return make()
    except (RuntimeError, ValueError):
        return None


@app.command()
def update() -> None:
    """Bring everything up to date: calendar, news, FRED history, prices, reactions.

    Steps that fail are reported and the rest still run. Exits with code 1 if any failed.
    """
    engine = make_engine(load_settings().database_url)

    def oanda_client():
        s = load_oanda_settings()
        return OandaClient(s.api_url, s.api_token)

    now = datetime.now(UTC)
    typer.echo(f"Update started {now.astimezone(UK):%Y-%m-%d %H:%M} UK time")
    results = run_update(
        engine,
        raw_data_dir(),
        now=now,
        fetch_calendar=fetch_this_week,
        finnhub=_optional(lambda: FinnhubClient(load_finnhub_api_key())),
        fred=_optional(lambda: FredClient(load_fred_api_key())),
        oanda=_optional(oanda_client),
        sentiment=finbert_scorer,
        ons=OnsClient(),
        outlook=OutlookSources(),
        minutes=market_minutes(CoinbaseClient(), None),
    )
    for r in results:
        status = "ok    " if r.ok else "FAILED"
        typer.echo(f"  {r.step:<10} {status}  {r.seconds:>6.1f} s  {r.message}")
    typer.echo(f"  total {sum(r.seconds for r in results):.1f} s")
    if not all(r.ok for r in results):
        raise typer.Exit(1)


@app.command("update-status")
def update_status(
    max_age: Annotated[int, typer.Option(min=1, help="Fail if older than this, hours.")] = 14,
) -> None:
    """Whether `fxlens update` has run lately. Exits 1 if not, so a scheduled job can warn
    about it. The longest normal gap is 12 hours, overnight."""
    engine = make_engine(load_settings().database_url)
    last = last_run(engine, "update")
    if last is None:
        typer.echo("No update has run in this database.")
        raise typer.Exit(1)
    hours = (datetime.now(UTC) - last).total_seconds() / 3600
    typer.echo(f"Last update: {last.astimezone(UK):%Y-%m-%d %H:%M} UK time, {hours:.1f} hours ago.")
    if hours > max_age:
        typer.echo("Updates have stopped. See docs/hosting.md.")
        raise typer.Exit(1)


alerts_app = typer.Typer(
    help="Telegram alerts shortly before high-impact USD and GBP releases, a summary "
    "of the GBP/USD move about an hour after each, paper trading results, price alerts "
    "and pretend spike trades.",
    no_args_is_help=True,
)
app.add_typer(alerts_app, name="alerts")
Lead = Annotated[int, typer.Option(min=1, max=1440, help="Minutes before a release to alert.")]


def _telegram() -> TelegramClient:
    try:
        s = load_telegram_settings()
    except RuntimeError as err:
        typer.echo(f"{err} See the README section on alerts.")
        raise typer.Exit(2) from None
    return TelegramClient(s.bot_token, s.chat_id)


def _stamp() -> str:
    return f"{datetime.now(UK):%Y-%m-%d %H:%M:%S}"


@alerts_app.command("chat-id")
def alerts_chat_id() -> None:
    """Show the chat ids that have messaged your bot. Message the bot once first."""
    try:
        chats = _telegram().chats()
    except TelegramError as err:
        typer.echo(f"Telegram error: {err}")
        raise typer.Exit(1) from None
    if not chats:
        typer.echo("No messages found. Send your bot any message in Telegram, then run this again.")
        raise typer.Exit(1)
    for chat_id, name in chats:
        typer.echo(f"{chat_id}  {name}")
    typer.echo("Put the id into .env as TELEGRAM_CHAT_ID=...")


@alerts_app.command("test")
def alerts_test() -> None:
    """Send a test message to check the bot token and chat id."""
    try:
        _telegram().send("FX Event Lens: test message. Alerts will arrive in this chat.")
    except TelegramError as err:
        typer.echo(f"Telegram error: {err}")
        raise typer.Exit(1) from None
    typer.echo("Sent. Check Telegram.")


@alerts_app.command("status")
def alerts_status(
    max_age: Annotated[int, typer.Option(min=1, help="Fail if older than this, minutes.")] = 30,
) -> None:
    """Whether the online timer (docs/hosting.md) is still doing its passes. Exits 1 if the
    last pass without errors is too old, so a scheduled job can warn about it."""
    engine = make_engine(load_settings().database_url)
    last = last_run(engine, TIMED_ALERTS)
    if last is None:
        typer.echo("The online timer has never finished a pass in this database.")
        raise typer.Exit(1)
    age = round((datetime.now(UTC) - last).total_seconds() / 60)
    typer.echo(f"Last online pass without errors: {last.astimezone(UK):%Y-%m-%d %H:%M}, {age} min.")
    if age > max_age:
        typer.echo("The timer has stopped or is failing. See docs/hosting.md.")
        raise typer.Exit(1)


def _summary_bars():
    """Candle fetcher for post-release summaries, or None without an OANDA token."""

    def client() -> OandaClient:
        s = load_oanda_settings()
        return OandaClient(s.api_url, s.api_token)

    made = _optional(client)
    return None if made is None else oanda_bars(made)


def _summary_prepare(engine):
    """Stores a release's prices before its summary goes out, so its page is ready."""

    def prepare(release_at: datetime, now: datetime) -> None:
        try:
            s = load_oanda_settings()
            prepare_release(engine, OandaClient(s.api_url, s.api_token), release_at, now)
        except requests.RequestException as err:  # the next `fxlens update` stores them
            typer.echo(f"Prices for the debrief not stored: {type(err).__name__}")

    return prepare


def _paper_quotes(engine):
    """Prices for paper trading: OANDA when there is a token, else stored candles."""

    def client() -> OandaClient:
        s = load_oanda_settings()
        return OandaClient(s.api_url, s.api_token)

    made = _optional(client)
    return stored_quotes(engine) if made is None else oanda_quotes(made)


def _price_minutes():
    """Minute prices for price alerts. GBP/USD alerts need an OANDA token, USDC-GBP none."""

    def client() -> OandaClient:
        s = load_oanda_settings()
        return OandaClient(s.api_url, s.api_token)

    return market_minutes(CoinbaseClient(), _optional(client))


@alerts_app.command("check")
def alerts_check(
    lead: Lead = 15,
    dry_run: Annotated[bool, typer.Option(help="Print the messages without sending.")] = False,
) -> None:
    """One pass: send an alert for each release due within the lead time, a summary for
    each alerted release whose hour has finished, the result of each paper trading rule
    whose exit has passed, each price alert whose price has been reached, and the pretend
    trades on USDC-GBP price spikes."""
    engine = make_engine(load_settings().database_url)
    now = datetime.now(UTC)
    note = refresh_calendar_if_stale(engine, fetch_this_week, raw_data_dir(), now)
    if note:
        typer.echo(note)
    send = None if dry_run else _telegram().send
    try:
        messages = check(engine, send, now, timedelta(minutes=lead))
    except TelegramError as err:
        typer.echo(f"Telegram error: {err}")
        raise typer.Exit(1) from None
    if not messages:
        typer.echo(f"Nothing due in the next {lead} minutes.")
    for text in messages:
        typer.echo(("Would send:\n" if dry_run else "Sent:\n") + text + "\n")
    bars = _summary_bars()
    summaries: list[str] = []
    if bars is None:
        typer.echo("No OANDA_API_TOKEN, so no post-release summaries.")
    else:
        try:
            summaries = summarise(
                engine, send, bars, now, _summary_prepare(engine), load_site_url()
            )
        except TelegramError as err:
            typer.echo(f"Telegram error: {err}")
            raise typer.Exit(1) from None
    if bars is not None and not summaries:
        typer.echo("No post-release summaries due (each is sent once, about 62 min after).")
    for text in summaries:
        typer.echo(("Would send:\n" if dry_run else "Sent:\n") + text + "\n")
    try:
        paper = run_paper(engine, send, _paper_quotes(engine), now, dry_run=dry_run)
    except TelegramError as err:
        typer.echo(f"Telegram error: {err}")
        raise typer.Exit(1) from None
    for text in paper:
        typer.echo(("Would send:\n" if dry_run else "Sent:\n") + text + "\n")
    try:
        prices = run_price_alerts(engine, send, _price_minutes(), now)
    except (TelegramError, requests.RequestException, RuntimeError) as err:
        typer.echo(f"Price alerts failed: {type(err).__name__}: {err}")
        raise typer.Exit(1) from None
    for text in prices:
        typer.echo(("Would send:\n" if dry_run else "Sent:\n") + text + "\n")
    try:
        spikes = run_spikes(engine, send, _price_minutes(), now, dry_run=dry_run)
    except (TelegramError, requests.RequestException) as err:
        typer.echo(f"Spike trades failed: {type(err).__name__}: {err}")
        raise typer.Exit(1) from None
    for text in spikes:
        typer.echo(("Would send:\n" if dry_run else "Sent:\n") + text + "\n")


@alerts_app.command("watch")
def alerts_watch(
    lead: Lead = 15,
    every: Annotated[int, typer.Option(min=10, help="Seconds between checks.")] = 60,
) -> None:
    """Check every minute until stopped (Ctrl+C), retrying after any error.

    A database or network outage is printed and the next check tries again.
    """
    engine = make_engine(load_settings().database_url)
    client = _telegram()
    if not client.chat_id:
        typer.echo("TELEGRAM_CHAT_ID is not set. Run `fxlens alerts chat-id` first.")
        raise typer.Exit(2)
    bars = _summary_bars()
    prepare = _summary_prepare(engine)
    quotes = _paper_quotes(engine)
    minutes = _price_minutes()
    typer.echo(f"{_stamp()} watching: alerts {lead} min before high-impact USD/GBP releases")
    if bars is None:
        typer.echo(f"{_stamp()} no OANDA_API_TOKEN, so no post-release summaries")
    while True:
        now = datetime.now(UTC)
        try:
            note = refresh_calendar_if_stale(engine, fetch_this_week, raw_data_dir(), now)
            if note:
                typer.echo(f"{_stamp()} {note}")
            for text in check(engine, client.send, now, timedelta(minutes=lead)):
                typer.echo(f"{_stamp()} sent:\n{text}")
            summaries = (
                summarise(engine, client.send, bars, now, prepare, load_site_url()) if bars else []
            )
            for text in summaries:
                typer.echo(f"{_stamp()} sent summary:\n{text}")
            for text in run_paper(engine, client.send, quotes, now):
                typer.echo(f"{_stamp()} paper trading:\n{text}")
            for text in run_price_alerts(engine, client.send, minutes, now):
                typer.echo(f"{_stamp()} sent price alert:\n{text}")
            for text in run_spikes(engine, client.send, minutes, now):
                typer.echo(f"{_stamp()} spike trades:\n{text}")
        except Exception as err:  # keep watching whatever went wrong
            typer.echo(f"{_stamp()} error, will retry: {type(err).__name__}: {err}")
        time.sleep(every)


paper_app = typer.Typer(
    help="Paper trading: save a backtest rule and track it on new releases. Results are "
    "worked out and sent to Telegram by `fxlens alerts watch`.",
    no_args_is_help=True,
)
app.add_typer(paper_app, name="paper")


@paper_app.command("add")
def paper_add(
    event: Annotated[str, typer.Option(help="Event code, e.g. US_CPI.")],
    entry: Annotated[
        int,
        typer.Option(
            min=MIN_ENTRY_MINUTES,
            max=MAX_EXIT_MINUTES - 1,
            help="Minutes after the release to enter. buy_usd and sell_usd can also enter "
            "before it (negative, down to -20).",
        ),
    ] = 1,
    exit_: Annotated[
        int,
        typer.Option(
            "--exit", min=2, max=MAX_EXIT_MINUTES, help="Minutes after the release to exit."
        ),
    ] = 60,
    mode: Annotated[
        str,
        typer.Option(
            help="follow: trade in the direction of the move at entry. fade: against it. "
            "buy_usd or sell_usd: always that way, whatever the move (min-move is not used)."
        ),
    ] = "follow",
    min_move: Annotated[
        float,
        typer.Option(min=0, help="Only trade if the move at entry is at least this many pips."),
    ] = 5.0,
    pair: Annotated[str, typer.Option(help="GBP_USD or EUR_USD.")] = "GBP_USD",
) -> None:
    """Start paper trading a rule. Only releases from now on count."""
    try:
        rule = Rule(entry, exit_, mode, Decimal(str(min_move)))  # type: ignore[arg-type]
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(2) from None
    engine = make_engine(load_settings().database_url)
    try:
        saved, created = add_rule(engine, event, pair, rule, datetime.now(UTC))
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(2) from None
    if created:
        typer.echo(f"Rule {saved.id} saved: {describe(saved)}")
    else:
        typer.echo(f"Already watching this rule as rule {saved.id}: {describe(saved)}")


@paper_app.command("list")
def paper_list() -> None:
    """Show every saved rule and its record so far."""
    engine = make_engine(load_settings().database_url)
    with engine.connect() as conn:
        rules = list_rules(conn)
        if not rules:
            typer.echo("No rules yet. Save one with `fxlens paper add --event US_CPI ...`.")
            return
        for r in rules:
            s = summarise_trades(trades_for(conn, r.id))
            since = r.created_at.astimezone(UK)
            status = (
                "watching"
                if r.stopped_at is None
                else f"stopped {r.stopped_at.astimezone(UK):%Y-%m-%d}"
            )
            typer.echo(f"{r.id}  {describe(r)}")
            typer.echo(
                f"   since {since:%Y-%m-%d %H:%M}, {status}. {s.releases} releases, "
                f"{s.trades} trades, {s.wins} won, net {_fmt(s.total_net)} pips"
            )


@paper_app.command("stop")
def paper_stop(rule_id: Annotated[int, typer.Argument(help="Rule number from `paper list`.")]):
    """Stop watching a rule. Its past trades are kept."""
    engine = make_engine(load_settings().database_url)
    stopped = stop_rule(engine, rule_id, datetime.now(UTC))
    if stopped is None:
        typer.echo(f"No rule {rule_id}.")
        raise typer.Exit(2)
    typer.echo(f"Stopped rule {rule_id}: {describe(stopped)}")


@paper_app.command("delete")
def paper_delete(rule_id: Annotated[int, typer.Argument(help="Rule number from `paper list`.")]):
    """Delete a stopped rule and its trades for good. Stop it first."""
    engine = make_engine(load_settings().database_url)
    try:
        deleted = delete_rule(engine, rule_id)
    except NotStopped as err:
        typer.echo(f"{err}: fxlens paper stop {rule_id}")
        raise typer.Exit(2) from None
    if deleted is None:
        typer.echo(f"No rule {rule_id}.")
        raise typer.Exit(2)
    typer.echo(f"Deleted rule {rule_id} and its trades: {describe(deleted)}")


def _rules_file() -> Path:
    return find_repo_root() / "data" / "paper-rules.json"


@paper_app.command("export")
def paper_export(
    path: Annotated[
        Path | None, typer.Argument(help="Where to write. Default: data/paper-rules.json.")
    ] = None,
) -> None:
    """Write every saved rule to a file, to copy to your other computer and import there."""
    import json

    engine = make_engine(load_settings().database_url)
    with engine.connect() as conn:
        data = export_rules(conn, datetime.now(UTC))
    target = path or _rules_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"{len(data['rules'])} rules written to {target}")
    typer.echo("Copy the file to the other computer and run `fxlens paper import` there.")


@paper_app.command("import")
def paper_import(
    path: Annotated[
        Path | None,
        typer.Argument(help="File from `paper export`. Default: data/paper-rules.json."),
    ] = None,
) -> None:
    """Add the rules from another computer's export, keeping their start times, so both
    record the same trades. Rules already here are left alone (a rule stopped there is
    stopped here too). Nothing is deleted."""
    import json

    source = path or _rules_file()
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        typer.echo(f"Cannot read {source}: {err}")
        raise typer.Exit(2) from None
    engine = make_engine(load_settings().database_url)
    try:
        r = import_rules(engine, data)
    except ValueError as err:
        typer.echo(str(err))
        raise typer.Exit(2) from None
    typer.echo(f"{r.added} added, {r.stopped} stopped, {r.unchanged} already here")
    for problem in r.problems:
        typer.echo(f"  left out: {problem}")
    if r.added:
        typer.echo("Their trades are filled in by `fxlens update` (no Telegram messages).")
