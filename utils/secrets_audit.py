"""Secrets inventory validator and rotation metadata helpers.

Checks required environment variable keys without exposing secret values, and
tracks recommended rotation intervals.
"""

from __future__ import annotations

import os
from typing import Dict, Iterable, List


DEFAULT_ROTATION_DAYS: Dict[str, int] = {
    "SECRET_KEY": 90,
    "DATABASE_URL": 180,
    "GEMINI_API_KEY": 90,
    "OPENAI_API_KEY": 90,
}


def audit_secret_presence(
    required_keys: Iterable[str] = DEFAULT_ROTATION_DAYS.keys(),
) -> Dict[str, object]:
    """Report which required secret environment variables are present or missing."""
    present: List[str] = []
    missing: List[str] = []
    for key in required_keys:
        if os.environ.get(key):
            present.append(key)
        else:
            missing.append(key)
    return {
        "present_count": len(present),
        "missing_count": len(missing),
        "missing_keys": sorted(missing),
        "all_present": len(missing) == 0,
    }
