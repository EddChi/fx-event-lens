"""Backtest of one simple rule around releases, with the real spread (spec section 18).
Pure functions, no I/O.

The rule: wait `entry` minutes after the release. If the mid price has moved at least
`min_move` pips from the baseline, trade in that direction ("follow") or against it
("fade"). Close the trade `exit` minutes after the release.

Fixed-direction rules (added 19 Dec 2026, spec section 24): "buy_usd" always buys USD,
which is a sell of GBP/USD or EUR/USD, and "sell_usd" always sells it. They ignore the
first move, so they can enter before the release too (a negative `entry`, down to
MIN_ENTRY_MINUTES, inside the stored window that starts 30 minutes before). Every pair in
pairs.py is quoted in USD, so buying USD is always a short of the pair.

Prices follow the reaction metrics (domain/reactions.py): the price at instant t is the
close of the newest candle stamped at or before t - 1 min, and it is stale (no trade) if
that candle ended 5 minutes or more before t. The baseline is the mid price at the release.

Costs: a long trade buys at the ask and sells at the bid, a short trade sells at the bid
and buys back at the ask, using the bid and ask closes of the same candles. So the
spread at entry and at exit is paid in full. Not modelled: slippage beyond the candle
close, a delay before the order fills, commission (OANDA's standard account has none, the
cost is the spread), and stop losses (they need bid and ask highs and lows, which are not
stored).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from statistics import median, stdev
from typing import Literal

from fxlens.domain.reactions import MAX_GAP, ONE_DP, ONE_MIN, PIP

Mode = Literal["follow", "fade", "buy_usd", "sell_usd"]
MODES = ("follow", "fade", "buy_usd", "sell_usd")
FIXED_MODES = ("buy_usd", "sell_usd")  # direction set in advance, no first move needed
MAX_EXIT_MINUTES = 120  # stored windows end 120 minutes after the release
MIN_ENTRY_MINUTES = -20  # fixed modes only: 20 minutes before the release


@dataclass(frozen=True)
class Quote:
    """One complete M1 candle's closes: mid, bid and ask."""

    ts: datetime
    mid: Decimal
    bid: Decimal | None
    ask: Decimal | None


@dataclass(frozen=True)
class Rule:
    entry: int  # minutes after the release
    exit: int  # minutes after the release
    mode: Mode = "follow"
    min_move: Decimal = Decimal(5)  # pips, same as "no clear first move" in section 17

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}, got {self.mode!r}")
        first = MIN_ENTRY_MINUTES if self.fixed else 1
        if not first <= self.entry < self.exit <= MAX_EXIT_MINUTES or self.exit < 1:
            raise ValueError(
                f"Need {first} <= entry < exit <= {MAX_EXIT_MINUTES} minutes and exit after "
                f"the release, got entry {self.entry} and exit {self.exit}"
            )
        if self.min_move < 0:
            raise ValueError("min_move must not be negative")
        if self.fixed:
            object.__setattr__(self, "min_move", Decimal(0))  # not used, so one value

    @property
    def fixed(self) -> bool:
        return self.mode in FIXED_MODES


@dataclass(frozen=True)
class Trade:
    release_at: datetime
    side: Literal["long", "short"] | None  # None when no trade was taken
    signal: Decimal | None  # mid move from the baseline at entry, in pips
    entry_price: Decimal | None  # ask for a long, bid for a short
    exit_price: Decimal | None  # bid for a long, ask for a short
    gross: Decimal | None  # mid to mid, in pips, before costs
    net: Decimal | None  # after paying the spread, in pips
    skipped: str | None  # why there is no trade


def _pips(delta: Decimal) -> Decimal:
    return (delta / PIP).quantize(ONE_DP)


def quote_at(quotes: Sequence[Quote], t: datetime) -> Quote | None:
    """The candle whose close is the last known price at instant t, or None if stale."""
    eligible = [q for q in quotes if q.ts <= t - ONE_MIN]
    if not eligible:
        return None
    last = max(eligible, key=lambda q: q.ts)
    if t - (last.ts + ONE_MIN) >= MAX_GAP:
        return None
    return last


def _skip(t0: datetime, reason: str, signal: Decimal | None = None) -> Trade:
    return Trade(t0, None, signal, None, None, None, None, reason)


def simulate(quotes: Sequence[Quote], t0: datetime, rule: Rule) -> Trade:
    """The trade the rule takes around a release at t0, or a skipped Trade saying why."""
    at_entry = quote_at(quotes, t0 + timedelta(minutes=rule.entry))
    at_exit = quote_at(quotes, t0 + timedelta(minutes=rule.exit))
    if rule.fixed:
        signal = None
        long = rule.mode == "sell_usd"  # selling USD is buying the pair
        if at_entry is None:
            return _skip(t0, f"no price at {minute_label(rule.entry)}")
    else:
        base = quote_at(quotes, t0)
        if base is None:
            return _skip(t0, "no price just before the release")
        if at_entry is None:
            return _skip(t0, f"no price at T+{rule.entry}")
        signal = _pips(at_entry.mid - base.mid)
        if abs(signal) < rule.min_move or signal == 0:
            return _skip(t0, f"move under {float(rule.min_move):g} pips at entry", signal)
        up = signal > 0
        long = up if rule.mode == "follow" else not up
    if at_exit is None:
        return _skip(t0, f"no price at T+{rule.exit}", signal)
    if None in (at_entry.bid, at_entry.ask, at_exit.bid, at_exit.ask):
        return _skip(t0, "no bid or ask price", signal)

    if long:
        entry_price, exit_price = at_entry.ask, at_exit.bid
        net = _pips(exit_price - entry_price)
        gross = _pips(at_exit.mid - at_entry.mid)
    else:
        entry_price, exit_price = at_entry.bid, at_exit.ask
        net = _pips(entry_price - exit_price)
        gross = _pips(at_entry.mid - at_exit.mid)
    side: Literal["long", "short"] = "long" if long else "short"
    return Trade(t0, side, signal, entry_price, exit_price, gross, net, None)


def minute_label(m: int) -> str:
    """T-5, T, T+1."""
    return "T" if m == 0 else f"T{m:+d}"


def first_minute(rule: Rule) -> int:
    """How many minutes from the release the prices must start: the baseline needs the
    candle before T, an early entry the candle before it."""
    return min(rule.entry, 0) - 10


@dataclass(frozen=True)
class Summary:
    releases: int
    trades: int
    wins: int  # net above zero
    total_net: Decimal | None  # pips, sum over trades
    mean_net: Decimal | None
    median_net: Decimal | None
    mean_gross: Decimal | None
    mean_cost: Decimal | None  # gross minus net: the spread paid per trade
    best: Decimal | None
    worst: Decimal | None
    # Average net divided by its standard error. Roughly, under 2 means the average could
    # well be luck; None with fewer than 3 trades or no spread in the results.
    t_score: Decimal | None = None


def summarise(trades: Sequence[Trade]) -> Summary:
    taken = [t for t in trades if t.net is not None and t.gross is not None]
    if not taken:
        return Summary(len(trades), 0, 0, None, None, None, None, None, None, None)
    nets = [t.net for t in taken]
    grosses = [t.gross for t in taken]
    n = len(taken)

    def q(x: Decimal) -> Decimal:
        return x.quantize(ONE_DP)

    return Summary(
        releases=len(trades),
        trades=n,
        wins=sum(1 for v in nets if v > 0),
        total_net=q(sum(nets, Decimal(0))),
        mean_net=q(sum(nets, Decimal(0)) / n),
        median_net=q(Decimal(median(nets))),
        mean_gross=q(sum(grosses, Decimal(0)) / n),
        mean_cost=q(sum((g - v for g, v in zip(grosses, nets, strict=True)), Decimal(0)) / n),
        best=max(nets),
        worst=min(nets),
        t_score=_t_score(nets),
    )


def _t_score(values: list[Decimal]) -> Decimal | None:
    if len(values) < 3:
        return None
    sd = Decimal(stdev(values))
    if sd == 0:
        return None
    mean = sum(values, Decimal(0)) / len(values)
    return (mean / (sd / Decimal(len(values)).sqrt())).quantize(Decimal("0.01"))
