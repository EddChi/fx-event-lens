"""US/UK clock-change weeks (spec section 4.2, item 2).

2026 clock changes: US on 8 Mar and 1 Nov; UK on 29 Mar and 25 Oct.
"""

from datetime import UTC, date, datetime, time

import pytest

from fxlens.domain.timeutil import local_to_utc

NY = "America/New_York"
LDN = "Europe/London"


@pytest.mark.parametrize(
    ("day", "local", "tz", "expected_utc"),
    [
        # US CPI at 08:30 New York.
        (date(2026, 3, 5), time(8, 30), NY, datetime(2026, 3, 5, 13, 30, tzinfo=UTC)),
        # US already on summer time, UK not yet: one hour earlier for a UK trader.
        (date(2026, 3, 12), time(8, 30), NY, datetime(2026, 3, 12, 12, 30, tzinfo=UTC)),
        (date(2026, 4, 2), time(8, 30), NY, datetime(2026, 4, 2, 12, 30, tzinfo=UTC)),
        # UK back on GMT (25 Oct), US still on summer time until 1 Nov.
        (date(2026, 10, 29), time(8, 30), NY, datetime(2026, 10, 29, 12, 30, tzinfo=UTC)),
        (date(2026, 12, 10), time(8, 30), NY, datetime(2026, 12, 10, 13, 30, tzinfo=UTC)),
        # ONS at 07:00 London, either side of the UK change.
        (date(2026, 3, 25), time(7, 0), LDN, datetime(2026, 3, 25, 7, 0, tzinfo=UTC)),
        (date(2026, 4, 1), time(7, 0), LDN, datetime(2026, 4, 1, 6, 0, tzinfo=UTC)),
        # BoE decision delayed to 12:02 on 8 May 2025 (BST).
        (date(2025, 5, 8), time(12, 2), LDN, datetime(2025, 5, 8, 11, 2, tzinfo=UTC)),
    ],
)
def test_local_to_utc(day, local, tz, expected_utc):
    assert local_to_utc(day, local, tz) == expected_utc


def test_result_is_utc_aware():
    result = local_to_utc(date(2026, 6, 1), time(8, 30), NY)
    assert result.tzinfo == UTC
