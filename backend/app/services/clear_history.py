"""Scoreboard window for the current strategy.

The Jets +9.5 close on November 8, 2026 at 4:10 PM Eastern is the first
trade that counts. Older closed trades stay stored for the calendar.
Adaptive NBA and NFL win rates are not part of this window.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SCOREBOARD_START = datetime(2026, 11, 8, 16, 10, tzinfo=ZoneInfo("America/New_York"))


def scoreboard_start_utc() -> datetime:
    """4:10 PM Eastern on November 8, 2026, as naive UTC."""
    return SCOREBOARD_START.astimezone(timezone.utc).replace(tzinfo=None)


def in_scoreboard(stamp: datetime | None) -> bool:
    return stamp is not None and stamp >= scoreboard_start_utc()
