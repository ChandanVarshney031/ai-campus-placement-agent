"""Two-way CalDAV calendar event serialization for deadlines and interview slots."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CalendarSlot:
    uid: str
    summary: str
    start_utc: datetime
    end_utc: datetime
    location: str = ""
    description: str = ""


def _fmt_ics(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%SZ")


def render_vcalendar(slots: list[CalendarSlot], prod_id: str = "-//PlacementAgent//CalDAV//EN") -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{prod_id}",
    ]
    for s in slots:
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{s.uid}",
            f"DTSTART:{_fmt_ics(s.start_utc)}",
            f"DTEND:{_fmt_ics(s.end_utc)}",
            f"SUMMARY:{s.summary}",
        ])
        if s.location:
            lines.append(f"LOCATION:{s.location}")
        if s.description:
            lines.append(f"DESCRIPTION:{s.description}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
