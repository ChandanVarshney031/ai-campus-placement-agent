"""DPDP Act readiness and legal compliance checklist utilities.

Tracks consent, purpose limitation, erasure readiness, grievance officer
metadata, and LLM subprocessor inventory checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class ComplianceControl:
    control_id: str
    category: str
    description: str
    implemented: bool = False


DPDP_REQUIRED_CONTROLS: List[ComplianceControl] = [
    ComplianceControl("dpdp-consent", "consent", "Explicit opt-in consent before collecting PII/voice/video."),
    ComplianceControl("dpdp-purpose", "purpose_limitation", "Data used strictly for declared placement prep purposes."),
    ComplianceControl("dpdp-erasure", "erasure", "User-initiated account and resume deletion workflow."),
    ComplianceControl("dpdp-grievance", "grievance", "Published grievance officer contact and SLA."),
    ComplianceControl("dpdp-subprocessors", "subprocessors", "Documented LLM and hosting subprocessor inventory."),
]


def evaluate_readiness(implemented_ids: List[str]) -> Dict[str, object]:
    """Compute DPDP compliance readiness score and list pending controls."""
    done = {cid.strip().lower() for cid in implemented_ids}
    pending = [
        {
            "control_id": c.control_id,
            "category": c.category,
            "description": c.description,
        }
        for c in DPDP_REQUIRED_CONTROLS
        if c.control_id.lower() not in done
    ]
    completed_count = len(DPDP_REQUIRED_CONTROLS) - len(pending)
    total = len(DPDP_REQUIRED_CONTROLS)
    return {
        "total_controls": total,
        "completed_controls": completed_count,
        "readiness_pct": round((completed_count / total) * 100.0, 1) if total else 100.0,
        "pending_controls": pending,
    }
