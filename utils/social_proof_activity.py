"""Social-proof activity indicator showing peer engagement on content."""
from __future__ import annotations

from typing import Dict


def build_social_proof(content_id: str, active_learners: int, completions_24h: int) -> Dict[str, object]:
    active = max(0, active_learners)
    done = max(0, completions_24h)
    return {
        "content_id": content_id,
        "active_learners": active,
        "completions_24h": done,
        "label": f"{active} peers practicing · {done} completed today",
    }
