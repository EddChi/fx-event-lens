"""Spread around a release, from bid/ask closes (spec section 22)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from fxlens.domain.backtest import Quote
from fxlens.domain.spread import release_spread, summarise_spreads

T0 = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
MID = D("1.30000")


def quotes(spreads: dict[int, str]) -> list[Quote]:
    """One candle per minute offset from T0, with the given spread in pips."""
    out = []
    for minute, pips in sorted(spreads.items()):
        half = D(pips) * D("0.0001") / 2
        out.append(Quote(T0 + timedelta(minutes=minute), MID, MID - half, MID + half))
    return out


def typical(last_candle: int = 59) -> dict[int, str]:
    s = {m: "1.2" for m in range(-30, -1)}  # normal before the release
    s.update({-1: "2.0", 0: "6.0", 1: "4.0", 2: "2.0"})  # wider just before and after
    s.update({m: "1.4" for m in range(3, last_candle + 1)})  # back within 1.25 x normal
    return s


def test_release_spread():
    r = release_spread(quotes(typical()), T0)
    assert r.normal == D("1.2")
    assert r.at_release == D("2.0")  # the close of the minute before the release
    assert r.by_minute[1] == D("6.0")  # the close of the first minute after it
    assert (r.peak, r.peak_minute) == (D("6.0"), 1)
    assert r.back_to_normal == 4  # 1.4 is within 1.25 x 1.2 = 1.5
    assert r.by_minute[-10] == D("1.2") and r.by_minute[30] == D("1.4")


def test_still_wide_or_missing_data():
    wide = typical()
    wide.update({m: "3.0" for m in range(3, 60)})
    assert release_spread(quotes(wide), T0).back_to_normal is None

    # Candles stop at T + 2: later minutes are stale, so nothing is guessed.
    short = release_spread(quotes(typical(last_candle=2)), T0)
    assert short.back_to_normal is None and short.by_minute[30] is None

    no_before = release_spread(quotes({m: "1.0" for m in range(0, 60)}), T0)
    assert no_before.normal is None and no_before.back_to_normal is None


def test_missing_bid_or_ask():
    q = [Quote(T0 + timedelta(minutes=m), MID, None, None) for m in range(-30, 60)]
    r = release_spread(q, T0)
    assert r.normal is None and r.peak is None


def test_summary():
    a = release_spread(quotes(typical()), T0)
    wide = typical()
    wide.update({0: "10.0", **{m: "3.0" for m in range(3, 60)}})
    b = release_spread(quotes(wide), T0)
    unusable = release_spread([], T0)

    s = summarise_spreads([a, b, unusable])

    assert s.releases == 2
    assert s.normal == D("1.2")
    assert s.peak == D("8.0")  # median of 6.0 and 10.0
    assert s.back_to_normal == D("4.0")  # b never got back, so it is not in the median
    assert s.not_back == 1
    first = next(m for m in s.minutes if m.minute == 1)
    assert (first.median, first.widest, first.releases) == (D("8.0"), D("10.0"), 2)
