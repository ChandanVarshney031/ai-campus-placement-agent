"""Calendar sync payload builder and conflict detector for interview slots.

Generates normalized calendar event payloads for mock sessions and drives,
and checks for time overlaps with existing scheduled blocks.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List


@dataclass(frozen=True)
class CalendarEvent:
    event_id: str
    title: str
    start_iso: str
    end_iso: str
    category: str = "interview"


def events_overlap(a: CalendarEvent, b: CalendarEvent) -> bool:
    """Return True if two ISO-8601 calendar events overlap in time."""
    a_start = datetime.fromisoformat(a.start_iso.replace("Z", "+00:00"))
    a_end = datetime.fromisoformat(a.end_iso.replace("Z", "+00:00"))
    b_start = datetime.fromisoformat(b.start_iso.replace("Z", "+00:00"))
    b_end = datetime.fromisoformat(b.end_iso.replace("Z", "+00:00"))
    return a_start < b_end and b_start < a_end


def find_schedule_conflicts(
    candidate_event: CalendarEvent,
    existing_events: List[CalendarEvent],
) -> List[Dict[str, str]]:
    """List any existing calendar events that conflict with the candidate slot."""
    return [
        {"event_id": ev.event_id, "title": ev.title, "start_iso": ev.start_iso}
        for ev in existing_events
        if ev.event_id != candidate_event.event_id and events_overlap(candidate_event, ev)
    ]
