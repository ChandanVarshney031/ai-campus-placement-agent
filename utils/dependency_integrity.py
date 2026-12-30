"""Dependency confusion and typosquatting protection helpers for lockfile checks."""
from __future__ import annotations

from typing import Iterable, List, Set


def levenshtein_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def detect_typosquats(
    packages: Iterable[str],
    trusted_packages: Set[str],
    max_distance: int = 2,
) -> List[dict]:
    findings: List[dict] = []
    trusted_lower = {p.lower(): p for p in trusted_packages}
    for pkg in packages:
        lower = pkg.lower()
        if lower in trusted_lower:
            continue
        for t_lower, t_orig in trusted_lower.items():
            dist = levenshtein_distance(lower, t_lower)
            if 0 < dist <= max_distance:
                findings.append({"package": pkg, "similar_to": t_orig, "distance": dist})
                break
    return findings
