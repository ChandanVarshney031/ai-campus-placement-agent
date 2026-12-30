"""Pomodoro session integration with automatic focus-log recording."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class PomodoroLogEntry:
    user_id: str
    topic: str
    focus_minutes: int
    completed: bool = True


class PomodoroLogger:
    def __init__(self) -> None:
        self.entries: List[PomodoroLogEntry] = []

    def log(self, user_id: str, topic: str, focus_minutes: int = 25, completed: bool = True) -> PomodoroLogEntry:
        entry = PomodoroLogEntry(user_id=user_id, topic=topic.strip(), focus_minutes=max(1, focus_minutes), completed=completed)
        self.entries.append(entry)
        return entry

    def total_minutes(self, user_id: str) -> int:
        return sum(e.focus_minutes for e in self.entries if e.user_id == user_id and e.completed)

    def summary_by_topic(self, user_id: str) -> Dict[str, int]:
        totals: Dict[str, int] = {}
        for e in self.entries:
            if e.user_id == user_id and e.completed:
                totals[e.topic] = totals.get(e.topic, 0) + e.focus_minutes
        return totals
