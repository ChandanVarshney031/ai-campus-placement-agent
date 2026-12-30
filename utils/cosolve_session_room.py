"""Co-solve ('solve together') shared session room state."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class CoSolveRoom:
    room_id: str
    problem_id: str
    participants: List[str] = field(default_factory=list)
    shared_notes: List[Dict[str, str]] = field(default_factory=list)

    def join(self, user_id: str) -> None:
        if user_id not in self.participants:
            self.participants.append(user_id)

    def post_note(self, user_id: str, text: str) -> None:
        self.shared_notes.append({"user_id": user_id, "text": text.strip()})
