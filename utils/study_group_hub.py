"""Study-group coordination hub tracking shared goals and reminders."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class StudyGroupHub:
    group_id: str
    goals: List[Dict[str, object]] = field(default_factory=list)
    reminders: List[str] = field(default_factory=list)

    def add_goal(self, title: str, due_date: str) -> None:
        self.goals.append({"title": title.strip(), "due_date": due_date, "done": False})

    def add_reminder(self, text: str) -> None:
        self.reminders.append(text.strip())

    def snapshot(self) -> Dict[str, object]:
        return {
            "group_id": self.group_id,
            "goal_count": len(self.goals),
            "reminders": list(self.reminders),
        }
