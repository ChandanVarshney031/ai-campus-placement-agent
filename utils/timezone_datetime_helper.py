"""Timezone-aware datetime-local parsing and UTC conversion helpers."""
from __future__ import annotations

from datetime import datetime, timezone


def parse_local_iso(value: str, tz_offset_minutes: int = 0) -> datetime:
    """Parse an HTML datetime-local string ('YYYY-MM-DDTHH:MM') and normalize to UTC."""
    from datetime import timedelta

    naive = datetime.fromisoformat(value.strip())
    tz = timezone(timedelta(minutes=tz_offset_minutes))
    return naive.replace(tzinfo=tz).astimezone(timezone.utc)


def format_for_datetime_local(dt_utc: datetime) -> str:
    return dt_utc.strftime("%Y-%m-%dT%H:%M")
