"""TDD red-green-refactor cycle tracker."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


CYCLE_ORDER = ("red", "green", "refactor")


@dataclass
class TddCycleTracker:
    phase: str = "red"
    completed_cycles: int = 0

    def advance(self) -> Dict[str, object]:
        idx = CYCLE_ORDER.index(self.phase)
        next_idx = (idx + 1) % len(CYCLE_ORDER)
        if next_idx == 0:
            self.completed_cycles += 1
        self.phase = CYCLE_ORDER[next_idx]
        return {"phase": self.phase, "completed_cycles": self.completed_cycles}
