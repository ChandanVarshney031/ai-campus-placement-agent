"""Multi-agent mock panel interview simulation sequencer and scorecard.

Sequences panel personas (technical -> behavioral -> manager -> Q&A), records
per-segment scores, and builds a consolidated report highlighting weak segments.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


PANEL_SEQUENCE = (
    "technical_interviewer",
    "behavioral_interviewer",
    "hiring_manager",
    "candidate_qa",
)


@dataclass
class SegmentScore:
    persona: str
    score: float
    feedback: str = ""


@dataclass
class MockPanelSession:
    session_id: str
    candidate_id: str
    target_role: str
    current_step: int = 0
    scores: List[SegmentScore] = field(default_factory=list)

    def current_persona(self) -> str:
        """Return the active persona for the current panel segment."""
        if self.current_step >= len(PANEL_SEQUENCE):
            return "completed"
        return PANEL_SEQUENCE[self.current_step]

    def advance(self, score: float, feedback: str = "") -> str:
        """Record a score for the active segment and advance to the next persona."""
        persona = self.current_persona()
        if persona == "completed":
            return persona
        clamped = round(min(100.0, max(0.0, float(score))), 2)
        self.scores.append(SegmentScore(persona=persona, score=clamped, feedback=feedback.strip()))
        self.current_step += 1
        return self.current_persona()


def build_panel_scorecard(session: MockPanelSession) -> Dict[str, object]:
    """Build a consolidated panel scorecard highlighting the weakest segment."""
    if not session.scores:
        return {
            "session_id": session.session_id,
            "target_role": session.target_role,
            "segments_completed": 0,
            "overall_score": 0.0,
            "weakest_segment": None,
            "breakdown": [],
        }

    overall = round(sum(s.score for s in session.scores) / len(session.scores), 2)
    weakest = min(session.scores, key=lambda s: s.score)
    return {
        "session_id": session.session_id,
        "target_role": session.target_role,
        "segments_completed": len(session.scores),
        "total_segments": len(PANEL_SEQUENCE),
        "overall_score": overall,
        "weakest_segment": weakest.persona,
        "weakest_score": weakest.score,
        "breakdown": [
            {"persona": s.persona, "score": s.score, "feedback": s.feedback}
            for s in session.scores
        ],
    }
