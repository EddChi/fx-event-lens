from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from fxlens.domain.paths import PATH_MINUTES, move_path
from fxlens.domain.reactions import Bar

T0 = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)


def bar(minute: int, close: str) -> Bar:
    return Bar(T0 + timedelta(minutes=minute), D(close), D(close), D(close))


def test_measures_from_the_last_price_before_the_release():
    bars = [bar(m, "1.3000") for m in range(-15, 0)] + [bar(m, "1.3010") for m in range(60)]
    path = move_path(bars, T0)
    assert path is not None and len(path) == len(PATH_MINUTES)
    at = dict(zip(PATH_MINUTES, path, strict=True))
    assert (at[-10], at[0], at[1], at[60]) == (0, 0, 10, 10)


def test_a_long_gap_is_missing_not_carried_forward():
    bars = [bar(m, "1.3000") for m in range(-15, 3)]
    at = dict(zip(PATH_MINUTES, move_path(bars, T0) or [], strict=True))
    assert at[7] == 0  # the last candle ended 4 minutes earlier
    assert at[8] is None


def test_no_price_before_the_release():
    assert move_path([bar(0, "1.3000")], T0) is None
