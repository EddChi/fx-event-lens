"""Reaction metrics around a release (spec section 6.2). Pure functions, no I/O.

The rules match the M1 notebook (notebooks/m1_us_cpi_2026_12.ipynb):

- Candles are stamped with their start time, so the close of the candle stamped s is the
  last price before s + 1 min. P(t) is the close of the newest candle stamped at or
  before t - 1 min.
- P(t) is NULL if that candle ended 5 minutes or more before t (stale price).
- Baseline B = P(T). pips_tN = (P(T + N min) - B) / pip.
- max_up_60, max_down_60 and range_60 use the highs and lows of candles stamped in
  [T, T + 60 min). They are NULL if that range has 5 or more missing minutes in a row.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

PIP = Decimal("0.0001")  # GBP/USD and EUR/USD
HORIZONS = (1, 5, 15, 60)
MAX_GAP = timedelta(minutes=5)
ONE_MIN = timedelta(minutes=1)
WINDOW = timedelta(minutes=60)
ONE_DP = Decimal("0.1")


@dataclass(frozen=True)
class Bar:
    """One complete mid-price candle."""

    ts: datetime
    h: Decimal
    l: Decimal  # noqa: E741
    c: Decimal


@dataclass(frozen=True)
class Reaction:
    baseline: Decimal | None
    pips_t1: Decimal | None
    pips_t5: Decimal | None
    pips_t15: Decimal | None
    pips_t60: Decimal | None
    max_up_60: Decimal | None
    max_down_60: Decimal | None
    range_60: Decimal | None
    null_reason: str | None

    def metrics(self) -> dict[str, Decimal | None]:
        return {
            "pips_t1": self.pips_t1,
            "pips_t5": self.pips_t5,
            "pips_t15": self.pips_t15,
            "pips_t60": self.pips_t60,
            "max_up_60": self.max_up_60,
            "max_down_60": self.max_down_60,
            "range_60": self.range_60,
        }


def _pips(delta: Decimal, pip: Decimal) -> Decimal:
    return (delta / pip).quantize(ONE_DP)


def price_at(bars: Sequence[Bar], t: datetime) -> Decimal | None:
    """Last known close at instant t, or None if there is none or it is stale."""
    eligible = [b for b in bars if b.ts <= t - ONE_MIN]
    if not eligible:
        return None
    last = max(eligible, key=lambda b: b.ts)
    if t - (last.ts + ONE_MIN) >= MAX_GAP:
        return None
    return last.c


def longest_missing_run(
    bars: Sequence[Bar], start: datetime, end: datetime
) -> tuple[int, datetime]:
    """Longest run of missing minutes among stamps in [start, end), and where it starts."""
    present = {b.ts for b in bars}
    best, best_start, run, run_start = 0, start, 0, start
    t = start
    while t < end:
        if t in present:
            run = 0
        else:
            if run == 0:
                run_start = t
            run += 1
            if run > best:
                best, best_start = run, run_start
        t += ONE_MIN
    return best, best_start


def reaction_metrics(bars: Sequence[Bar], t0: datetime, pip: Decimal = PIP) -> Reaction:
    """Metrics for a release at t0 (UTC) from complete M1 candles around it."""
    reasons: list[str] = []
    baseline = price_at(bars, t0)
    if baseline is None:
        nulls = dict.fromkeys(
            ("pips_t1", "pips_t5", "pips_t15", "pips_t60", "max_up_60", "max_down_60", "range_60")
        )
        reason = f"no price in the {MAX_GAP.seconds // 60} minutes before the release"
        return Reaction(baseline=None, **nulls, null_reason=reason)

    moves: dict[str, Decimal | None] = {}
    for n in HORIZONS:
        t = t0 + timedelta(minutes=n)
        p = price_at(bars, t)
        moves[f"pips_t{n}"] = None if p is None else _pips(p - baseline, pip)
        if p is None:
            reasons.append(f"stale price at T+{n}")

    window = [b for b in bars if t0 <= b.ts < t0 + WINDOW]
    gap, gap_start = longest_missing_run(bars, t0, t0 + WINDOW)
    if gap >= MAX_GAP.seconds // 60 or not window:
        up = down = rng = None
        reasons.append(f"{gap} missing minutes from {gap_start:%H:%M} UTC")
    else:
        high = max(b.h for b in window)
        low = min(b.l for b in window)
        up, down, rng = (
            _pips(high - baseline, pip),
            _pips(low - baseline, pip),
            _pips(high - low, pip),
        )

    return Reaction(
        baseline=baseline,
        **moves,
        max_up_60=up,
        max_down_60=down,
        range_60=rng,
        null_reason="; ".join(reasons) or None,
    )
