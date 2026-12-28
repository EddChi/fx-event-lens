"""Which releases count towards the usual figures (spec section 34).

The databases can hold releases since 2017, but the typical moves, the alerts and the
backtests keep to the recent ones: quiet years and the swings of 2020 say little about the
next release.
"""

from datetime import UTC, datetime

RECENT_FROM = datetime(2025, 1, 1, tzinfo=UTC)
