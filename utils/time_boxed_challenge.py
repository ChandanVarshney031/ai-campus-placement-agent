"""Time-boxed challenge mode with countdown timer state."""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Dict


@dataclass
class TimeBoxedChallenge:
    challenge_id: str
    duration_seconds: int
    started_at: float | None = None

    def start(self) -> None:
        self.started_at = time.time()

    def status(self) -> Dict[str, object]:
        if self.started_at is None:
            return {"challenge_id": self.challenge_id, "remaining_seconds": self.duration_seconds, "expired": False}
        elapsed = time.time() - self.started_at
        remaining = max(0, int(round(self.duration_seconds - elapsed)))
        return {"challenge_id": self.challenge_id, "remaining_seconds": remaining, "expired": remaining == 0}
