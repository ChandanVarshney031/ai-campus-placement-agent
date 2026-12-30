"""Placement-cell drive management with eligibility rules and shortlist workflows."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Set


@dataclass(frozen=True)
class EligibilityRule:
    min_cgpa: float = 0.0
    max_backlogs: int = 0
    allowed_branches: Set[str] = field(default_factory=set)


@dataclass(frozen=True)
class StudentCandidate:
    student_id: str
    cgpa: float
    backlogs: int
    branch: str


def check_eligibility(candidate: StudentCandidate, rule: EligibilityRule) -> tuple[bool, List[str]]:
    reasons: List[str] = []
    if candidate.cgpa < rule.min_cgpa:
        reasons.append("cgpa_below_minimum")
    if candidate.backlogs > rule.max_backlogs:
        reasons.append("too_many_backlogs")
    if rule.allowed_branches and candidate.branch.upper() not in {b.upper() for b in rule.allowed_branches}:
        reasons.append("branch_not_eligible")
    return (len(reasons) == 0, reasons)


def build_shortlist(candidates: Iterable[StudentCandidate], rule: EligibilityRule) -> Dict[str, List[str]]:
    shortlisted: List[str] = []
    rejected: List[str] = []
    for candidate in candidates:
        ok, _ = check_eligibility(candidate, rule)
        (shortlisted if ok else rejected).append(candidate.student_id)
    return {"shortlisted": shortlisted, "rejected": rejected}
