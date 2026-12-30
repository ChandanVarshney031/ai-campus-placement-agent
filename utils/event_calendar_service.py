"""Conference, hackathon, drive, and workshop event calendar helpers.

Supports community event submission models, filtering by type/city/mode,
deadline countdowns, and RFC-5545 iCal export for saved events.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional


EVENT_TYPES = ("hackathon", "drive", "workshop", "conference")


@dataclass(frozen=True)
class CalendarOpportunity:
    """Single curated opportunity event (hackathon, workshop, drive, conference)."""

    event_id: str
    title: str
    event_type: str
    organizer: str
    event_date: str  # YYYY-MM-DD
    registration_deadline: str  # YYYY-MM-DD
    city: str = "Online"
    is_online: bool = True
    url: str = ""
    verified: bool = False
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def filter_events(
    events: List[CalendarOpportunity],
    event_type: Optional[str] = None,
    city: Optional[str] = None,
    online_only: bool = False,
    verified_only: bool = False,
) -> List[CalendarOpportunity]:
    """Filter calendar events by type, city, online mode, and verification status."""
    t_filter = event_type.strip().lower() if event_type else ""
    c_filter = city.strip().lower() if city else ""
    matched: List[CalendarOpportunity] = []
    for ev in events:
        if t_filter and ev.event_type.lower() != t_filter:
            continue
        if c_filter and c_filter not in ev.city.lower():
            continue
        if online_only and not ev.is_online:
            continue
        if verified_only and not ev.verified:
            continue
        matched.append(ev)
    matched.sort(key=lambda e: (e.registration_deadline, e.event_date, e.title))
    return matched


def compute_event_countdowns(
    events: List[CalendarOpportunity],
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Annotate events with days left until registration deadline."""
    ref = today or date.today()
    rows: List[Dict[str, Any]] = []
    for ev in events:
        try:
            due_dt = date.fromisoformat(ev.registration_deadline.strip())
            days_left = (due_dt - ref).days
        except ValueError:
            days_left = -1
        row = ev.to_dict()
        row["days_to_deadline"] = days_left
        row["registration_open"] = days_left >= 0
        rows.append(row)
    return rows


def export_events_ical(events: List[CalendarOpportunity]) -> str:
    """Export saved events as a minimal RFC-5545 iCalendar (.ics) string."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Campus Placement Agent//Event Calendar//EN",
    ]
    for ev in events:
        dt_start = ev.event_date.replace("-", "")
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{ev.event_id}@ai-campus-placement-agent",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{dt_start}",
                f"SUMMARY:{ev.title} ({ev.organizer})",
                f"LOCATION:{ev.city}",
                f"URL:{ev.url}",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
