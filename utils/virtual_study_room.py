"""Virtual study room state with whiteboard strokes and voice-chat participants."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class VirtualStudyRoom:
    room_id: str
    voice_participants: List[str] = field(default_factory=list)
    whiteboard_events: List[Dict[str, object]] = field(default_factory=list)

    def join_voice(self, user_id: str) -> None:
        if user_id not in self.voice_participants:
            self.voice_participants.append(user_id)

    def add_stroke(self, user_id: str, points: List[tuple[float, float]], color: str = "#111111") -> None:
        self.whiteboard_events.append({"user_id": user_id, "points": points, "color": color})
