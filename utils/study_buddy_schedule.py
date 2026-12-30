"""Study-buddy finder matching students by overlapping availability slots."""
from __future__ import annotations

from typing import Dict, List, Set


def find_study_buddies(
    user_slots: Set[str],
    candidates: Dict[str, Set[str]],
    requester_id: str,
) -> List[Dict[str, object]]:
    matches: List[Dict[str, object]] = []
    for uid, slots in candidates.items():
        if uid == requester_id:
            continue
        overlap = sorted(user_slots & slots)
        if overlap:
            matches.append({"user_id": uid, "shared_slots": overlap, "overlap_count": len(overlap)})
    matches.sort(key=lambda m: (-int(m["overlap_count"]), str(m["user_id"])))
    return matches
