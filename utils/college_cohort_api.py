"""College read-only cohort API payload and webhook signing helpers.

Generates aggregate-only cohort stats (no per-student PII) and HMAC-SHA256
signatures for milestone webhook deliveries.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Dict, List


def build_cohort_stats(readiness_scores: List[float], min_cohort: int = 5) -> Dict[str, object]:
    """Aggregate readiness scores for a college cohort without exposing PII."""
    if len(readiness_scores) < max(1, min_cohort):
        return {"visible": False, "sample_size": len(readiness_scores), "min_cohort": min_cohort}
    clamped = [min(100.0, max(0.0, float(s))) for s in readiness_scores]
    avg = sum(clamped) / len(clamped)
    ready_count = sum(1 for s in clamped if s >= 70.0)
    return {
        "visible": True,
        "sample_size": len(clamped),
        "avg_readiness_score": round(avg, 2),
        "placement_ready_count": ready_count,
        "placement_ready_pct": round((ready_count / len(clamped)) * 100.0, 2),
    }


def sign_webhook_payload(payload: Dict[str, object], secret: str) -> str:
    """Compute an HMAC-SHA256 signature for an outbound college webhook payload."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
