"""Paper trading: saved backtest rules tracked on new releases (spec section 23).

A rule is the backtest's rule (domain/backtest.py) for one event and one pair. After each
release of that event that comes after the rule was saved, once the exit minute has passed,
a pass works out the trade the rule would have taken, at the real bid and ask, stores it in
paper_trades and sends one Telegram message per release time with the result and the
rule's running record. No order is ever placed.

`fxlens alerts check` and `watch` run a pass, so on the alerts machine it happens about two
minutes after each exit. Prices come straight from OANDA (or, without an OANDA token, from
stored candles, which `fxlens update` fills). A release whose candles are not there yet is
left for the next pass. A trade recorded more than LATE after its exit (the machine was off)
is stored without a message, so a pile of old results does not arrive at once.

Releases are found the same way as on This Week: the newest Forex Factory snapshot plus
stored releases. Each rule gets at most one trade per release time.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, and_, delete, insert, select, update
from sqlalchemy.engine import Connection

from fxlens.backtest import load_quotes
from fxlens.db.models import EventDefinition, PaperRule, PaperTrade
from fxlens.domain.backtest import (
    Quote,
    Rule,
    Summary,
    Trade,
    first_minute,
    minute_label,
    simulate,
    summarise,
)
from fxlens.pairs import PAIRS
from fxlens.sources.oanda import CandleRequest, OandaClient, parse_candles
from fxlens.upcoming import upcoming_events

UK = ZoneInfo("Europe/London")
DELAY = timedelta(minutes=2)  # after the exit minute, so OANDA has marked the candle complete
LATE = timedelta(hours=6)
IMPACTS = {"high", "medium", "low"}

FetchQuotes = Callable[[str, datetime, datetime], list[Quote]]


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


@dataclass(frozen=True)
class SavedRule:
    id: int
    event_code: str
    event_name: str
    pair: str
    rule: Rule
    created_at: datetime
    stopped_at: datetime | None


def _saved(row: Any, names: dict[str, str]) -> SavedRule:
    return SavedRule(
        id=row.id,
        event_code=row.event_code,
        event_name=names.get(row.event_code, row.event_code),
        pair=row.pair,
        rule=Rule(row.entry_minutes, row.exit_minutes, row.mode, row.min_move),  # type: ignore[arg-type]
        created_at=_utc(row.created_at),
        stopped_at=None if row.stopped_at is None else _utc(row.stopped_at),
    )


def _names(conn: Connection) -> dict[str, str]:
    return dict(conn.execute(select(EventDefinition.code, EventDefinition.name)).all())  # type: ignore[arg-type]


def list_rules(conn: Connection, active_only: bool = False) -> list[SavedRule]:
    """Saved rules, oldest first."""
    query = select(*PaperRule.__table__.c).order_by(PaperRule.id)
    if active_only:
        query = query.where(PaperRule.stopped_at.is_(None))
    names = _names(conn)
    return [_saved(row, names) for row in conn.execute(query)]


def get_rule(conn: Connection, rule_id: int) -> SavedRule | None:
    row = conn.execute(select(*PaperRule.__table__.c).where(PaperRule.id == rule_id)).one_or_none()
    return None if row is None else _saved(row, _names(conn))


def add_rule(
    engine: Engine, event_code: str, pair: str, rule: Rule, now: datetime
) -> tuple[SavedRule, bool]:
    """Save a rule. Returns (rule, True), or (the existing rule, False) when the same rule
    is already being watched. Raises ValueError for an unknown event or pair, or an event
    whose currency is not in the pair."""
    code, pair = event_code.upper(), pair.upper()
    if pair not in PAIRS:
        raise ValueError(f"Unknown pair {pair!r}, expected one of {', '.join(PAIRS)}")
    with engine.begin() as conn:
        currency = conn.scalar(select(EventDefinition.currency).where(EventDefinition.code == code))
        if currency is None:
            raise ValueError(f"Unknown event {code!r}")
        if currency not in PAIRS[pair]:
            raise ValueError(f"{code} is a {currency} event, so it does not move {pair}")
        same = conn.scalar(
            select(PaperRule.id).where(
                and_(
                    PaperRule.stopped_at.is_(None),
                    PaperRule.event_code == code,
                    PaperRule.pair == pair,
                    PaperRule.mode == rule.mode,
                    PaperRule.entry_minutes == rule.entry,
                    PaperRule.exit_minutes == rule.exit,
                    PaperRule.min_move == rule.min_move,
                )
            )
        )
        if same is not None:
            existing = get_rule(conn, same)
            assert existing is not None
            return existing, False
        new_id = conn.execute(
            insert(PaperRule)
            .values(
                event_code=code,
                pair=pair,
                mode=rule.mode,
                entry_minutes=rule.entry,
                exit_minutes=rule.exit,
                min_move=rule.min_move,
                created_at=now,
            )
            .returning(PaperRule.id)
        ).scalar_one()
        saved = get_rule(conn, new_id)
        assert saved is not None
        return saved, True


def stop_rule(engine: Engine, rule_id: int, now: datetime) -> SavedRule | None:
    """Stop watching a rule. Its trades are kept. None if there is no such rule."""
    with engine.begin() as conn:
        conn.execute(
            update(PaperRule)
            .where(PaperRule.id == rule_id, PaperRule.stopped_at.is_(None))
            .values(stopped_at=now)
        )
        return get_rule(conn, rule_id)


class NotStopped(Exception):
    """A rule must be stopped before it can be deleted."""


def delete_rule(engine: Engine, rule_id: int) -> SavedRule | None:
    """Delete a stopped rule and its trades for good. None if there is no such rule.
    Raises NotStopped for a rule that is still running, so a record is never lost by one
    click."""
    with engine.begin() as conn:
        rule = get_rule(conn, rule_id)
        if rule is None:
            return None
        if rule.stopped_at is None:
            raise NotStopped(f"Rule {rule_id} is still running: stop it first")
        conn.execute(delete(PaperTrade).where(PaperTrade.rule_id == rule_id))
        conn.execute(delete(PaperRule).where(PaperRule.id == rule_id))
        return rule


def describe(r: SavedRule) -> str:
    """One line, e.g. 'US CPI: fade the move at T+1 (5 pips or more), exit at T+60, GBP/USD'
    or 'US CPI: buy USD at T-1, exit at T+60, GBP/USD'."""
    pair = r.pair.replace("_", "/")
    if r.rule.fixed:
        action = "buy" if r.rule.mode == "buy_usd" else "sell"
        how = f"{action} USD at {minute_label(r.rule.entry)}"
    else:
        size = f" ({float(r.rule.min_move):g} pips or more)" if r.rule.min_move > 0 else ""
        how = f"{r.rule.mode} the move at T+{r.rule.entry}{size}"
    return f"{r.event_name}: {how}, exit at T+{r.rule.exit}, {pair}"


def trades_for(conn: Connection, rule_id: int) -> list[Trade]:
    """A rule's stored results, oldest first."""
    rows = conn.execute(
        select(*PaperTrade.__table__.c)
        .where(PaperTrade.rule_id == rule_id)
        .order_by(PaperTrade.release_at_utc)
    )
    return [
        Trade(
            release_at=_utc(t.release_at_utc),
            side=t.side,  # type: ignore[arg-type]
            signal=t.signal,
            entry_price=t.entry_price,
            exit_price=t.exit_price,
            gross=t.gross,
            net=t.net,
            skipped=t.skipped,
        )
        for t in rows
    ]


def due_releases(conn: Connection, r: SavedRule, now: datetime) -> list[datetime]:
    """Release times of the rule's event after it was saved, whose exit minute has passed
    (plus DELAY), that have no stored result yet. Oldest first."""
    wait = timedelta(minutes=r.rule.exit) + DELAY
    if now - wait <= r.created_at:
        return []
    currency = conn.scalar(
        select(EventDefinition.currency).where(EventDefinition.code == r.event_code)
    )
    found = {
        e.release_at_utc
        for e in upcoming_events(conn, r.created_at, now, {currency}, IMPACTS)  # type: ignore[arg-type]
        if e.event_code == r.event_code
        and e.release_at_utc > r.created_at
        and e.release_at_utc + wait <= now
    }
    done = {
        _utc(t)
        for t in conn.scalars(select(PaperTrade.release_at_utc).where(PaperTrade.rule_id == r.id))
    }
    return sorted(found - done)


def oanda_quotes(client: OandaClient) -> FetchQuotes:
    """Complete M1 candles with bid and ask, straight from OANDA, for [start, end)."""

    def fetch(pair: str, start: datetime, end: datetime) -> list[Quote]:
        rows = parse_candles(client.fetch(CandleRequest(pair, "M1", start, end)), pair, "M1")
        return [Quote(r["ts_utc"], r["c"], r["bid_c"], r["ask_c"]) for r in rows if r["complete"]]

    return fetch


def stored_quotes(engine: Engine) -> FetchQuotes:
    """The same from stored candles, for a machine without an OANDA token."""

    def fetch(pair: str, start: datetime, end: datetime) -> list[Quote]:
        with engine.connect() as conn:
            return load_quotes(conn, pair, start, end)

    return fetch


def _signed(value: Decimal | None) -> str:
    return "-" if value is None else f"{value:+.1f}"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def record_line(r: SavedRule, s: Summary) -> str:
    since = r.created_at.astimezone(UK)
    head = f"Record since {since.day} {since:%b}: "
    if s.trades == 0:
        return head + f"no trades yet from {_plural(s.releases, 'release')}."
    line = (
        f"{_plural(s.trades, 'trade')} from {_plural(s.releases, 'release')}, "
        f"{s.wins} won, net {_signed(s.total_net)} pips"
    )
    if s.trades > 1:
        line += f", average {_signed(s.mean_net)}"
    return head + line + "."


def trade_lines(r: SavedRule, t: Trade) -> list[str]:
    pair = r.pair.replace("_", "/")
    if t.side is None:
        reason = t.skipped or "no trade"
        if t.signal is not None:
            reason += f" ({_signed(t.signal)} at T+{r.rule.entry})"
        return [f"No trade: {reason}."]
    e, x = minute_label(r.rule.entry), minute_label(r.rule.exit)
    if t.side == "long":
        how = (
            f"Bought {pair} at {t.entry_price:.5f} (ask) at {e}, "
            f"sold at {t.exit_price:.5f} (bid) at {x}"
        )
    else:
        how = (
            f"Sold {pair} at {t.entry_price:.5f} (bid) at {e}, "
            f"bought back at {t.exit_price:.5f} (ask) at {x}"
        )
    first = (
        f"{how}." if t.signal is None else f"{pair} moved {_signed(t.signal)} pips by {e}. {how}."
    )
    return [
        first,
        f"Result {_signed(t.net)} pips after the spread ({_signed(t.gross)} before).",
    ]


def compose(release_at: datetime, results: Sequence[tuple[SavedRule, Trade, Summary]]) -> str:
    local = release_at.astimezone(UK)
    events = ", ".join(dict.fromkeys(r.event_name for r, _, _ in results))
    lines = [f"Paper trading: {events}, {local:%H:%M} UK time, {local:%a} {local.day} {local:%b}"]
    for r, trade, summary in results:
        lines += ["", describe(r), *trade_lines(r, trade), record_line(r, summary)]
    return "\n".join(lines)


def run_paper(
    engine: Engine,
    send: Callable[[str], None] | None,
    fetch: FetchQuotes,
    now: datetime,
    dry_run: bool = False,
    min_age: timedelta = timedelta(0),
) -> list[str]:
    """One pass. Records each due result and sends one message per release time.

    send=None records without sending (the quiet pass in `fxlens update`). dry_run=True
    records and sends nothing; the messages are only returned. min_age leaves alone any
    release whose exit is more recent than that, so the quiet pass never records a result
    before the alerts job has had the chance to announce it.

    A send that fails raises before anything is recorded, so the next pass retries.
    """
    with engine.connect() as conn:
        rules = list_rules(conn, active_only=True)
        due = {r.id: due_releases(conn, r, now) for r in rules}
    by_time: dict[datetime, list[SavedRule]] = {}
    for r in rules:
        for t0 in due[r.id]:
            by_time.setdefault(t0, []).append(r)

    cache: dict[tuple[str, datetime, datetime], list[Quote]] = {}
    texts = []
    for t0 in sorted(by_time):
        results: list[tuple[SavedRule, Trade, Summary]] = []
        for r in by_time[t0]:
            exit_at = t0 + timedelta(minutes=r.rule.exit)
            if now - exit_at < min_age:
                continue
            start = t0 + timedelta(minutes=first_minute(r.rule))
            key = (r.pair, start, exit_at)
            if key not in cache:
                cache[key] = fetch(r.pair, start, exit_at)
            quotes = cache[key]
            if not quotes:
                continue  # nothing yet: try again on the next pass
            if quotes[-1].ts < exit_at - timedelta(minutes=1) and now - exit_at < LATE:
                continue  # the exit candle is not complete yet
            trade = simulate(quotes, t0, r.rule)
            with engine.connect() as conn:
                summary = summarise([*trades_for(conn, r.id), trade])
            results.append((r, trade, summary))
        if not results:
            continue
        text = compose(t0, results)
        texts.append(text)
        if dry_run:
            continue
        announce = send is not None and all(
            now - (t0 + timedelta(minutes=r.rule.exit)) < LATE for r, _, _ in results
        )
        if announce:
            assert send is not None
            send(text)
        with engine.begin() as conn:
            for r, trade, _ in results:
                conn.execute(
                    insert(PaperTrade).values(
                        rule_id=r.id,
                        release_at_utc=t0,
                        side=trade.side,
                        signal=trade.signal,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        gross=trade.gross,
                        net=trade.net,
                        skipped=trade.skipped,
                        recorded_at=now,
                        message_sent_at=now if announce else None,
                    )
                )
    return texts


EXPORT_VERSION = 1


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def export_rules(conn: Connection, now: datetime) -> dict:
    """Every saved rule, running or stopped, as plain data for `fxlens paper import` on
    another machine. Trades are not exported: the other machine works them out again from
    the same prices, which gives the same results."""
    return {
        "version": EXPORT_VERSION,
        "exported_at": _iso(now),
        "rules": [
            {
                "event": r.event_code,
                "pair": r.pair,
                "mode": r.rule.mode,
                "entry": r.rule.entry,
                "exit": r.rule.exit,
                "min_move": float(r.rule.min_move),
                "created_at": _iso(r.created_at),
                "stopped_at": _iso(r.stopped_at),
            }
            for r in list_rules(conn)
        ],
    }


@dataclass(frozen=True)
class ImportResult:
    added: int
    stopped: int  # already here, now stopped as in the file
    unchanged: int
    problems: list[str]  # rules left out, and why


def _parse_time(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"not a time: {value!r}")
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"time without a zone: {value!r}")
    return t.astimezone(UTC)


def import_rules(engine: Engine, data: dict) -> ImportResult:
    """Add the rules from export_rules() that this machine does not have, keeping each
    rule's start time (and stop time), so both machines count the same releases. A rule
    counts as the same when its settings and start time match. Rules deleted on the other
    machine are not deleted here."""
    if not isinstance(data, dict) or data.get("version") != EXPORT_VERSION:
        raise ValueError("Not a paper rules file from `fxlens paper export` (version 1)")
    added = stopped = unchanged = 0
    problems: list[str] = []
    for i, item in enumerate(data.get("rules") or [], start=1):
        try:
            code, pair = str(item["event"]).upper(), str(item["pair"]).upper()
            rule = Rule(
                int(item["entry"]),
                int(item["exit"]),
                item["mode"],
                Decimal(str(item.get("min_move", 0))),
            )
            created = _parse_time(item["created_at"])
            ended = _parse_time(item.get("stopped_at"))
            if created is None:
                raise ValueError("no created_at")
        except (KeyError, TypeError, ValueError) as err:
            problems.append(f"rule {i}: {err}")
            continue
        with engine.begin() as conn:
            currency = conn.scalar(
                select(EventDefinition.currency).where(EventDefinition.code == code)
            )
            if currency is None:
                problems.append(f"rule {i}: unknown event {code} (run `fxlens seed`?)")
                continue
            if pair not in PAIRS or currency not in PAIRS[pair]:
                problems.append(f"rule {i}: {code} does not move {pair}")
                continue
            row = conn.execute(
                select(PaperRule.id, PaperRule.stopped_at).where(
                    and_(
                        PaperRule.event_code == code,
                        PaperRule.pair == pair,
                        PaperRule.mode == rule.mode,
                        PaperRule.entry_minutes == rule.entry,
                        PaperRule.exit_minutes == rule.exit,
                        PaperRule.min_move == rule.min_move,
                        PaperRule.created_at == created,
                    )
                )
            ).first()
            if row is None:
                conn.execute(
                    insert(PaperRule).values(
                        event_code=code,
                        pair=pair,
                        mode=rule.mode,
                        entry_minutes=rule.entry,
                        exit_minutes=rule.exit,
                        min_move=rule.min_move,
                        created_at=created,
                        stopped_at=ended,
                    )
                )
                added += 1
            elif ended is not None and row.stopped_at is None:
                conn.execute(
                    update(PaperRule).where(PaperRule.id == row.id).values(stopped_at=ended)
                )
                stopped += 1
            else:
                unchanged += 1
    return ImportResult(added, stopped, unchanged, problems)
