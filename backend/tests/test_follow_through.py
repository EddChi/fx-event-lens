from decimal import Decimal as D

import pytest

from fxlens.domain.follow_through import follow_through


@pytest.mark.parametrize(
    ("first", "later", "expected"),
    [
        (D("-9.1"), D("-43.7"), "kept"),  # 10 Dec 2026 US CPI, the M1 check
        (D(8), D(8), "kept"),
        (D(8), D(3), "gave-back"),
        (D(-8), D(-2), "gave-back"),
        (D(8), D(-1), "reversed"),
        (D(-8), D(0), "reversed"),
        (D("4.9"), D(30), "unclear"),
        (D(-5), D(-6), "kept"),
        (None, D(10), None),
        (D(10), None, None),
    ],
)
def test_follow_through_matches_the_frontend_rules(first, later, expected):
    assert follow_through(first, later) == expected
