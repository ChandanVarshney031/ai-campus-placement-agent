"""xAPI statement builder for LMS integration (Moodle/Canvas/LRS).

Constructs normalized xAPI-compatible completion statements for roadmap modules.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict


def build_xapi_completion_statement(
    actor_email: str,
    activity_id: str,
    activity_name: str,
    score_scaled: float,
) -> Dict[str, object]:
    """Create a minimal xAPI completion statement for an external LRS."""
    scaled = round(min(1.0, max(0.0, float(score_scaled))), 2)
    return {
        "actor": {"mbox": f"mailto:{actor_email.strip()}"},
        "verb": {"id": "http://adlnet.gov/expapi/verbs/completed", "display": {"en-US": "completed"}},
        "object": {"id": activity_id.strip(), "definition": {"name": {"en-US": activity_name.strip()}}},
        "result": {"score": {"scaled": scaled}, "completion": True},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
