"""Reaction metrics on hand-built candles (spec section 6.2)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from fxlens.domain.reactions import Bar, longest_missing_run, price_at, reaction_metrics

T = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
MIN = timedelta(minutes=1)


def flat(start: datetime, end: datetime, price: str = "1.30000") -> dict[datetime, Bar]:
    """One candle per minute in [start, end), all at the same price."""
    p = D(price)
    out, t = {}, start
    while t < end:
        out[t] = Bar(t, p, p, p)
        t += MIN
    return out


def at(minutes: int) -> datetime:
    return T + minutes * MIN


def bars_with(**changes) -> list[Bar]:
    """Flat candles from T-30 to T+120 with some replaced. Keys look like m5 or m_1."""
    bars = flat(at(-30), at(121))
    for key, value in changes.items():
        ts = at(int(key[1:].replace("_", "-")))
        if value is None:
            bars.pop(ts)
        else:
            h, low, c = (D(v) for v in value)
            bars[ts] = Bar(ts, h, low, c)
    return sorted(bars.values(), key=lambda b: b.ts)


def test_worked_example_from_the_spec():
    bars = bars_with(
        m_1=("1.30250", "1.30200", "1.30239"),  # 13:29 close is the baseline
        m0=("1.30432", "1.30100", "1.30148"),  # release minute: spike up, close lower
        m4=("1.30200", "1.30080", "1.30092"),  # 13:34 close is P(T+5)
        m45=("1.30100", "1.29792", "1.29850"),
        m60=("1.31000", "1.29000", "1.30000"),  # stamped T+60: outside the max window
    )
    r = reaction_metrics(bars, T)
    assert r.baseline == D("1.30239")
    assert r.pips_t1 == D("-9.1")  # 1.30148
    assert r.pips_t5 == D("-14.7")  # 1.30092
    assert r.pips_t15 == D("-23.9")  # flat 1.30000
    assert r.pips_t60 == D("-23.9")  # T+59 candle, flat
    assert r.max_up_60 == D("19.3")
    assert r.max_down_60 == D("-44.7")
    assert r.range_60 == D("64.0")
    assert r.null_reason is None


def test_missing_minute_uses_last_earlier_close():
    bars = bars_with(m3=("1.30100", "1.30100", "1.30100"), m4=None)
    assert price_at(bars, at(5)) == D("1.30100")


def test_four_missing_minutes_are_allowed_five_are_not():
    four = bars_with(m20=None, m21=None, m22=None, m23=None)
    assert reaction_metrics(four, T).max_up_60 == D("0.0")
    five = bars_with(m20=None, m21=None, m22=None, m23=None, m24=None)
    r = reaction_metrics(five, T)
    assert r.max_up_60 is None and r.range_60 is None
    assert r.pips_t15 is not None and r.pips_t60 is not None  # gap is between them
    assert r.null_reason == "5 missing minutes from 13:50 UTC"


def test_stale_price_is_null_not_filled():
    gone = {f"m{i}": None for i in range(0, 10)}  # 13:30 to 13:39 missing
    r = reaction_metrics(bars_with(**gone), T)
    assert r.pips_t1 is not None  # 13:29 close is 1 minute old
    assert r.pips_t5 is None  # 13:29 close is 5 minutes old at 13:35
    assert r.pips_t15 is not None
    assert "stale price at T+5" in r.null_reason
    assert "10 missing minutes from 13:30 UTC" in r.null_reason


def test_no_baseline():
    gone = {f"m_{i}": None for i in range(1, 31)}
    r = reaction_metrics(bars_with(**gone), T)
    assert r.baseline is None
    assert all(v is None for v in r.metrics().values())
    assert r.null_reason == "no price in the 5 minutes before the release"


def test_longest_missing_run():
    bars = bars_with(m2=None, m3=None, m7=None)
    assert longest_missing_run(bars, T, at(60)) == (2, at(2))
