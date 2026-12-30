"""Government scheme and apprenticeship tracker (PMKVY, NAPS, state programs)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Set


@dataclass(frozen=True)
class SchemeProgram:
    scheme_id: str
    name: str
    program_type: str  # e.g. "apprenticeship", "skilling", "stipend"
    state: str = "ALL"
    eligibility_tags: Set[str] = field(default_factory=set)


def filter_schemes(
    schemes: Iterable[SchemeProgram],
    state: str | None = None,
    program_type: str | None = None,
) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    for s in schemes:
        if state and s.state.upper() not in ("ALL", state.upper()):
            continue
        if program_type and s.program_type.lower() != program_type.lower():
            continue
        results.append({
            "scheme_id": s.scheme_id,
            "name": s.name,
            "program_type": s.program_type,
            "state": s.state,
            "eligibility_tags": sorted(s.eligibility_tags),
        })
    return results
