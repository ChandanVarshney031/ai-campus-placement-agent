"""xAPI/SCORM grade-passback statement queue and retry payload builders.

Wraps practice completion events into queued xAPI statements with retry
counters for reliable LMS grade passback.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict


def create_xapi_queue_item(
    actor_email: str,
    module_id: str,
    score_pct: float,
    passed: bool,
) -> Dict[str, Any]:
    """Create a retry-safe queued xAPI statement payload for LMS passback."""
    clamped = round(min(100.0, max(0.0, float(score_pct))), 2)
    return {
        "attempts": 0,
        "max_attempts": 5,
        "queued_at": datetime.now(timezone.utc).isoformat(),
        "statement": {
            "actor": {"mbox": f"mailto:{actor_email.strip()}"},
            "verb": {"id": "http://adlnet.gov/expapi/verbs/passed" if passed else "http://adlnet.gov/expapi/verbs/failed"},
            "object": {"id": module_id.strip()},
            "result": {"score": {"scaled": round(clamped / 100.0, 2)}, "success": bool(passed)},
        },
    }
