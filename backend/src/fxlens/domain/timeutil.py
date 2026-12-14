"""Time handling. Everything is stored in UTC; local times are converted with IANA zones."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo


def local_to_utc(day: date, local_time: time, tz_name: str) -> datetime:
    """Convert a wall-clock time in `tz_name` on `day` to an aware UTC datetime.

    Never hard-code offsets: the US and UK change clocks on different dates.
    """
    local = datetime.combine(day, local_time, tzinfo=ZoneInfo(tz_name))
    return local.astimezone(UTC)
