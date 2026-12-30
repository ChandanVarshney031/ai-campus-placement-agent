"""Skill-tree visualization helper computing locked/unlocked node states."""
from __future__ import annotations

from typing import Dict, List, Set


def evaluate_skill_tree(dependencies: Dict[str, List[str]], mastered: Set[str]) -> List[Dict[str, str]]:
    nodes: List[Dict[str, str]] = []
    for skill, reqs in sorted(dependencies.items()):
        if skill in mastered:
            status = "mastered"
        elif all(r in mastered for r in reqs):
            status = "unlocked"
        else:
            status = "locked"
        nodes.append({"skill": skill, "status": status})
    return nodes
