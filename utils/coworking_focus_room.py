"""Synchronized co-working focus rooms with presence and ambient timer helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class FocusRoom:
    room_id: str
    topic: str
    ambient_minutes: int = 50
    running: bool = False
    remaining_seconds: int = 3000
    participants: Dict[str, str] = field(default_factory=dict)

    def join(self, user_id: str, status: str = "focusing") -> None:
        self.participants[user_id] = status

    def leave(self, user_id: str) -> None:
        self.participants.pop(user_id, None)

    def set_status(self, user_id: str, status: str) -> None:
        if user_id in self.participants:
            self.participants[user_id] = status

    def start(self) -> None:
        self.running = True
        if self.remaining_seconds <= 0:
            self.remaining_seconds = self.ambient_minutes * 60

    def tick(self, elapsed_seconds: int) -> int:
        if not self.running:
            return self.remaining_seconds
        self.remaining_seconds = max(0, self.remaining_seconds - max(0, elapsed_seconds))
        if self.remaining_seconds == 0:
            self.running = False
        return self.remaining_seconds

    def snapshot(self) -> Dict[str, object]:
        return {
            "room_id": self.room_id,
            "topic": self.topic,
            "running": self.running,
            "remaining_seconds": self.remaining_seconds,
            "active_count": len(self.participants),
            "participants": dict(self.participants),
        }
