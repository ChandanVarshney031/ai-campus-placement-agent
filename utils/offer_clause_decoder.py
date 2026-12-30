"""Notice-period, bond, probation, and non-compete offer clause decoder.

Analyzes pasted offer-letter clauses to provide plain-language explanations,
risk ratings, and practical negotiation talking points.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any, Dict, List


@dataclass(frozen=True)
class ClauseFinding:
    """Decoded result for a single matched offer-letter clause pattern."""

    clause_type: str
    risk_level: str  # "low", "medium", "high"
    explanation: str
    negotiation_tip: str
    matched_excerpt: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


CLAUSE_PATTERNS: List[Dict[str, str]] = [
    {
        "type": "service_bond",
        "pattern": r"\b(bond|liquidated damages|training cost recovery|minimum tenure)\b",
        "risk": "high",
        "explanation": "Requires you to stay for a fixed duration or pay a financial penalty if you resign early.",
        "tip": "Ask for the exact penalty schedule, prorated reduction over time, and exemptions for higher studies.",
    },
    {
        "type": "notice_period",
        "pattern": r"\b(notice period|90 days|3 months notice|buyout)\b",
        "risk": "medium",
        "explanation": "Specifies how many days you must serve (or pay in lieu of) after submitting a resignation.",
        "tip": "Clarify whether notice buyout is permitted and confirm the notice period during probation vs confirmation.",
    },
    {
        "type": "non_compete",
        "pattern": r"\b(non-compete|non compete|restrictive covenant|competitor)\b",
        "risk": "high",
        "explanation": "Attempts to restrict you from joining competing companies for a period after leaving.",
        "tip": "Request narrowing the clause strictly to confidentiality/non-solicitation rather than broad employment bans.",
    },
    {
        "type": "probation_terms",
        "pattern": r"\b(probation|confirmation period|at-will)\b",
        "risk": "low",
        "explanation": "Defines an initial evaluation period before full employee confirmation.",
        "tip": "Check the probation duration, evaluation criteria, and whether benefits apply immediately.",
    },
    {
        "type": "clawback",
        "pattern": r"\b(clawback|repayment of joining bonus|sign-on bonus recovery)\b",
        "risk": "medium",
        "explanation": "Requires returning a joining bonus or relocation stipend if you exit before a milestone date.",
        "tip": "Confirm the clawback window (ideally ≤12 months) and request prorated repayment terms.",
    },
]


def decode_offer_clauses(clause_text: str) -> Dict[str, Any]:
    """Scan offer-letter text for notable clauses and assign an overall risk rating."""
    cleaned = " ".join(clause_text.strip().split())
    if not cleaned:
        return {"overall_risk": "low", "findings": [], "disclaimer": "Not legal advice."}

    findings: List[ClauseFinding] = []
    for spec in CLAUSE_PATTERNS:
        match = re.search(spec["pattern"], cleaned, flags=re.IGNORECASE)
        if not match:
            continue
        start = max(0, match.start() - 40)
        end = min(len(cleaned), match.end() + 40)
        excerpt = cleaned[start:end]
        findings.append(
            ClauseFinding(
                clause_type=spec["type"],
                risk_level=spec["risk"],
                explanation=spec["explanation"],
                negotiation_tip=spec["tip"],
                matched_excerpt=excerpt,
            )
        )

    risk_levels = {f.risk_level for f in findings}
    if "high" in risk_levels:
        overall = "high"
    elif "medium" in risk_levels:
        overall = "medium"
    else:
        overall = "low"

    return {
        "overall_risk": overall,
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
        "disclaimer": "Informational summary only — consult a qualified lawyer for binding legal advice.",
    }
