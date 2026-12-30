"""Mentor availability calendar and slot-booking manager."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class MentorCalendar:
    mentor_id: str
    open_slots: List[str] = field(default_factory=list)
    booked_slots: Dict[str, str] = field(default_factory=dict)

    def book(self, slot: str, mentee_id: str) -> bool:
        if slot not in self.open_slots or slot in self.booked_slots:
            return False
        self.booked_slots[slot] = mentee_id
        self.open_slots.remove(slot)
        return True
