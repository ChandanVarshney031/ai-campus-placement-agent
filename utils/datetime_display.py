"""Central date/timezone display formatting helpers honoring user timezone prefs.

Converts UTC timestamps into target timezones (e.g. Asia/Kolkata) and renders
consistent relative-time labels ('in 3h', '2d ago') across templates and reports.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Optional


FIXED_OFFSET_HOURS: Dict[str, float] = {
    "UTC": 0.0,
    "Asia/Kolkata": 5.5,
    "IST": 5.5,
    "America/New_York": -5.0,
    "America/Los_Angeles": -8.0,
    "Europe/London": 0.0,
    "Asia/Singapore": 8.0,
}


def parse_utc_datetime(value: str | datetime) -> datetime:
    """Parse an ISO-8601 string or datetime into a timezone-aware UTC datetime."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    cleaned = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_datetime(
    value: str | datetime,
    tz_name: str = "Asia/Kolkata",
    fmt: str = "%d %b %Y, %I:%M %p",
) -> str:
    """Format a UTC datetime string into the user's preferred display timezone."""
    utc_dt = parse_utc_datetime(value)
    offset_hours = FIXED_OFFSET_HOURS.get(tz_name.strip(), 5.5)
    target_tz = timezone(timedelta(hours=offset_hours))
    local_dt = utc_dt.astimezone(target_tz)
    return f"{local_dt.strftime(fmt)} ({tz_name.strip() or 'IST'})"


def format_relative_time(
    value: str | datetime,
    now: Optional[datetime] = None,
) -> str:
    """Return a concise relative time string such as 'in 3h', '2d ago', or 'just now'."""
    target = parse_utc_datetime(value)
    ref = parse_utc_datetime(now) if now else datetime.now(timezone.utc)
    delta_seconds = int((target - ref).total_seconds())
    abs_sec = abs(delta_seconds)

    if abs_sec < 60:
        return "just now"
    if abs_sec < 3600:
        mins = abs_sec // 60
        return f"in {mins}m" if delta_seconds > 0 else f"{mins}m ago"
    if abs_sec < 86400:
        hrs = abs_sec // 3600
        return f"in {hrs}h" if delta_seconds > 0 else f"{hrs}h ago"
    days = abs_sec // 86400
    return f"in {days}d" if delta_seconds > 0 else f"{days}d ago"
