"""Skill-tag autocomplete backed by a lightweight platform skill taxonomy."""
from __future__ import annotations

from typing import Iterable, List


DEFAULT_TAXONOMY: tuple[str, ...] = (
    "Python", "Java", "JavaScript", "TypeScript", "C++", "SQL", "PostgreSQL",
    "React", "Next.js", "Node.js", "Flask", "Django", "FastAPI", "Docker",
    "Kubernetes", "AWS", "GCP", "Git", "System Design", "Data Structures",
)


def autocomplete_skills(
    query: str,
    taxonomy: Iterable[str] = DEFAULT_TAXONOMY,
    limit: int = 8,
) -> List[str]:
    q = query.strip().lower()
    if not q:
        return list(taxonomy)[: max(0, limit)]
    starts = [s for s in taxonomy if s.lower().startswith(q)]
    contains = [s for s in taxonomy if q in s.lower() and not s.lower().startswith(q)]
    return (starts + contains)[: max(0, limit)]
