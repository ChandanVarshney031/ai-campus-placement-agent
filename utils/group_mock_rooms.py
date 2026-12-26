"""Group mock interview room management and peer rubric aggregation.

Supports structured peer mock sessions with role rotation, rubric scoring
per peer evaluator, AI-ready session summaries, and interview history export.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


DEFAULT_RUBRIC_DIMENSIONS = (
    "communication",
    "problem_solving",
    "technical_depth",
    "structure",
)


@dataclass
class PeerScore:
    evaluator_id: str
    candidate_id: str
    scores: Dict[str, float]
    notes: str = ""
    submitted_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class MockRoom:
    room_id: str
    topic: str
    participants: List[str]
    current_round: int = 0
    scores: List[PeerScore] = field(default_factory=list)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def current_roles(self) -> Dict[str, object]:
        """Return the active candidate, interviewer, and observers for this round."""
        if not self.participants:
            return {"candidate": None, "interviewer": None, "observers": []}
        n = len(self.participants)
        cand_idx = self.current_round % n
        inter_idx = (self.current_round + 1) % n if n > 1 else cand_idx
        observers = [
            p for i, p in enumerate(self.participants) if i not in (cand_idx, inter_idx)
        ]
        return {
            "round": self.current_round + 1,
            "candidate": self.participants[cand_idx],
            "interviewer": self.participants[inter_idx],
            "observers": observers,
        }

    def rotate_roles(self) -> Dict[str, object]:
        """Advance to the next round and rotate participant roles."""
        self.current_round += 1
        return self.current_roles()


def record_peer_score(
    room: MockRoom,
    evaluator_id: str,
    candidate_id: str,
    scores: Dict[str, float],
    notes: str = "",
) -> PeerScore:
    """Validate and record a peer rubric score in the mock interview room."""
    clamped = {
        dim: round(min(5.0, max(1.0, float(scores.get(dim, 3.0)))), 2)
        for dim in DEFAULT_RUBRIC_DIMENSIONS
    }
    entry = PeerScore(
        evaluator_id=evaluator_id,
        candidate_id=candidate_id,
        scores=clamped,
        notes=notes.strip(),
    )
    room.scores.append(entry)
    return entry


def summarize_candidate_scores(room: MockRoom, candidate_id: str) -> Dict[str, object]:
    """Aggregate peer rubric scores for a candidate into a session summary."""
    entries = [s for s in room.scores if s.candidate_id == candidate_id]
    if not entries:
        return {
            "candidate_id": candidate_id,
            "evaluations": 0,
            "averages": {},
            "overall": 0.0,
            "strengths": [],
            "growth_areas": [],
        }

    averages: Dict[str, float] = {}
    for dim in DEFAULT_RUBRIC_DIMENSIONS:
        vals = [e.scores.get(dim, 0.0) for e in entries]
        averages[dim] = round(sum(vals) / len(vals), 2)

    overall = round(sum(averages.values()) / len(averages), 2)
    strengths = [d for d, v in averages.items() if v >= 4.0]
    growth_areas = [d for d, v in averages.items() if v < 3.5]

    return {
        "candidate_id": candidate_id,
        "evaluations": len(entries),
        "averages": averages,
        "overall": overall,
        "strengths": strengths,
        "growth_areas": growth_areas,
        "notes": [e.notes for e in entries if e.notes],
    }


def export_room_to_history(room: MockRoom) -> Dict[str, object]:
    """Convert a completed mock interview room into an interview history record."""
    return {
        "room_id": room.room_id,
        "topic": room.topic,
        "rounds_completed": room.current_round + 1 if room.participants else 0,
        "participants": list(room.participants),
        "summaries": [
            summarize_candidate_scores(room, pid) for pid in room.participants
        ],
        "created_at": room.created_at,
    }
