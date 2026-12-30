"""Community peer-matching engine pairing students by skill similarity."""
from __future__ import annotations

from typing import Dict, List, Set, Tuple


def pair_by_skills(profiles: Dict[str, Set[str]]) -> List[Tuple[str, str, int]]:
    users = sorted(profiles)
    used: Set[str] = set()
    pairs: List[Tuple[str, str, int]] = []
    for u in users:
        if u in used:
            continue
        best_partner = None
        best_overlap = -1
        for v in users:
            if v == u or v in used:
                continue
            overlap = len({s.lower() for s in profiles[u]} & {s.lower() for s in profiles[v]})
            if overlap > best_overlap:
                best_overlap = overlap
                best_partner = v
        if best_partner is not None:
            used.add(u)
            used.add(best_partner)
            pairs.append((u, best_partner, best_overlap))
    return pairs
