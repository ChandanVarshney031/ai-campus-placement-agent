"""Typed dataclass DTOs for core blueprint-to-template contracts.

Provides explicit schemas for analysis results, application tracker items,
and interview session summaries to reduce silent dict-key mismatches.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class AnalysisResultDTO:
    analysis_id: str
    overall_score: float
    matched_skills: List[str] = field(default_factory=list)
    missing_skills: List[str] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TrackerItemDTO:
    item_id: str
    company: str
    role: str
    status: str = "saved"
    deadline: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InterviewSessionDTO:
    session_id: str
    mode: str
    score: float
    feedback_summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
