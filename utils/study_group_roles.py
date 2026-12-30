"""Study-group roles rotation kit helpers."""
from __future__ import annotations

from typing import Dict, List


DEFAULT_ROLES = ("facilitator", "timekeeper", "notetaker", "interviewer")


def rotate_roles(
    members: List[str],
    week: int,
    roles: tuple[str, ...] = DEFAULT_ROLES,
) -> Dict[str, str]:
    if not members:
        return {}
    offset = max(0, week) % len(members)
    ordered = members[offset:] + members[:offset]
    return {
        ordered[i]: roles[i % len(roles)]
        for i in range(len(ordered))
    }
