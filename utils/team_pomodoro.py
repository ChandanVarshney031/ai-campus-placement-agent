"""Team Pomodoro session state, shared cycles, and leaderboard helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class PomodoroCycle:
    focus_minutes: int = 25
    break_minutes: int = 5
    current_phase: str = "focus"
    completed_cycles: int = 0

    def advance_phase(self) -> str:
        if self.current_phase == "focus":
            self.current_phase = "break"
            self.completed_cycles += 1
        else:
            self.current_phase = "focus"
        return self.current_phase


@dataclass
class TeamPomodoroSession:
    session_id: str
    host_id: str
    cycle: PomodoroCycle = field(default_factory=PomodoroCycle)
    minutes_by_user: Dict[str, int] = field(default_factory=dict)

    def join(self, user_id: str) -> None:
        self.minutes_by_user.setdefault(user_id, 0)

    def complete_focus_block(self) -> int:
        credited = self.cycle.focus_minutes
        for user_id in list(self.minutes_by_user):
            self.minutes_by_user[user_id] += credited
        self.cycle.advance_phase()
        return credited

    def leaderboard(self) -> List[Dict[str, object]]:
        ranked = sorted(
            self.minutes_by_user.items(),
            key=lambda kv: (-kv[1], kv[0]),
        )
        return [
            {"rank": idx + 1, "user_id": user_id, "focus_minutes": mins}
            for idx, (user_id, mins) in enumerate(ranked)
        ]
