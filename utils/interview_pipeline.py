"""Multi-round interview pipeline tracker per company drive."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


STAGE_ORDER = ("applied", "oa", "technical_1", "technical_2", "hr", "offer", "rejected")


@dataclass
class DriveRound:
    round_name: str
    status: str = "pending"
    notes: str = ""


@dataclass
class CompanyPipeline:
    company: str
    role: str
    stage: str = "applied"
    rounds: List[DriveRound] = field(default_factory=list)

    def advance_stage(self, new_stage: str, notes: str = "") -> str:
        stage = new_stage.lower()
        if stage not in STAGE_ORDER:
            raise ValueError(f"Invalid stage: {new_stage}")
        self.stage = stage
        self.rounds.append(DriveRound(round_name=stage, status="completed", notes=notes))
        return self.stage

    def progress_pct(self) -> float:
        if self.stage == "rejected":
            return 0.0
        active_stages = STAGE_ORDER[:-1]
        idx = active_stages.index(self.stage)
        return round((idx / (len(active_stages) - 1)) * 100.0, 1)

    def to_dict(self) -> Dict[str, object]:
        return {
            "company": self.company,
            "role": self.role,
            "stage": self.stage,
            "progress_pct": self.progress_pct(),
            "rounds": [{"round_name": r.round_name, "status": r.status, "notes": r.notes} for r in self.rounds],
        }
