"""Multi-step quest chain engine tracking progress and rewards."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class QuestChain:
    quest_id: str
    steps: List[str]
    completed_steps: List[str] = field(default_factory=list)

    def complete_step(self, step: str) -> Dict[str, object]:
        if step in self.steps and step not in self.completed_steps:
            self.completed_steps.append(step)
        done = len(self.completed_steps) == len(self.steps)
        return {
            "quest_id": self.quest_id,
            "completed": len(self.completed_steps),
            "total": len(self.steps),
            "finished": done,
        }
