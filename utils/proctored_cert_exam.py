"""Proctored 'Placement Ready' certification exam blueprint and verification helpers.

Defines multi-section exam pools, proctoring-lite integrity scoring, cutoff
evaluation, and tamper-evident verification hashes for issued certificates.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
from typing import Any, Dict


DEFAULT_CERT_CUTOFF_PCT = 75.0


@dataclass(frozen=True)
class CertExamResult:
    """Evaluated outcome of a proctored certification exam attempt."""

    certificate_id: str
    student_name: str
    score_pct: float
    integrity_score: float
    passed: bool
    issued_at: str
    verification_hash: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def evaluate_cert_exam(
    student_name: str,
    section_scores: Dict[str, float],
    tab_switches: int = 0,
    clipboard_events: int = 0,
    cutoff_pct: float = DEFAULT_CERT_CUTOFF_PCT,
) -> CertExamResult:
    """Score a certification exam attempt with proctoring-lite integrity signals."""
    vals = [min(100.0, max(0.0, float(v))) for v in section_scores.values()]
    score_pct = round(sum(vals) / len(vals), 2) if vals else 0.0
    penalty = max(0, int(tab_switches)) * 8.0 + max(0, int(clipboard_events)) * 6.0
    integrity = round(max(0.0, min(100.0, 100.0 - penalty)), 2)
    passed = score_pct >= float(cutoff_pct) and integrity >= 70.0

    issued_at = datetime.now(timezone.utc).isoformat()
    payload = f"{student_name}|{score_pct}|{integrity}|{issued_at}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    cert_id = f"CERT-{digest[:10].upper()}"
    return CertExamResult(
        certificate_id=cert_id,
        student_name=student_name.strip(),
        score_pct=score_pct,
        integrity_score=integrity,
        passed=passed,
        issued_at=issued_at,
        verification_hash=digest,
    )
