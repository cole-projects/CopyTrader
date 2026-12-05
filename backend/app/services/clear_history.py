"""Scoreboard window for the current strategy.

The current strategy (copying ropetard live) started on December 4, 2026 at 5:38 PM Eastern, when
the live trader was switched. Every scoreboard figure (Account, Performance, NBA vs NFL, Latency,
Paper) counts from here. Older trades stay stored for the calendar and history, and each earlier
strategy keeps its own totals under PREVIOUS_STRATEGIES ("Previous traders" on Account).
Adaptive NBA and NFL win rates are not part of this window.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

SCOREBOARD_START = datetime(2026, 12, 4, 17, 38, tzinfo=ET)

# Earlier strategies, oldest first: (name, first trade that counted, end).
PREVIOUS_STRATEGIES = (
    ("BreakTheBank", datetime(2026, 11, 8, 16, 10, tzinfo=ET), SCOREBOARD_START),
)


def _naive_utc(stamp: datetime) -> datetime:
    return stamp.astimezone(timezone.utc).replace(tzinfo=None)


def scoreboard_start_utc() -> datetime:
    """Start of the current strategy, as naive UTC."""
    return _naive_utc(SCOREBOARD_START)


def in_scoreboard(stamp: datetime | None) -> bool:
    return stamp is not None and stamp >= scoreboard_start_utc()


def previous_windows() -> list[tuple[str, datetime, datetime]]:
    """(name, start, end) of each earlier strategy, newest first, as naive UTC."""
    return [(name, _naive_utc(start), _naive_utc(end)) for name, start, end in reversed(PREVIOUS_STRATEGIES)]


def in_window(stamp: datetime | None, start: datetime, end: datetime) -> bool:
    return stamp is not None and start <= stamp < end
