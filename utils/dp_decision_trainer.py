"""DP decision trainer: tabulation vs memoization vs greedy guidance."""
from __future__ import annotations

from typing import Dict


def recommend_paradigm(
    has_optimal_substructure: bool,
    has_overlapping_subproblems: bool,
    greedy_choice_proven: bool = False,
    deep_recursion_risk: bool = False,
) -> Dict[str, str]:
    if not has_optimal_substructure:
        return {"paradigm": "backtracking_or_search", "reason": "Optimal substructure is absent."}
    if greedy_choice_proven:
        return {"paradigm": "greedy", "reason": "Local greedy choice leads to a globally optimal solution."}
    if not has_overlapping_subproblems:
        return {"paradigm": "divide_and_conquer", "reason": "Subproblems are independent."}
    if deep_recursion_risk:
        return {"paradigm": "tabulation", "reason": "Bottom-up DP avoids stack overflow on deep inputs."}
    return {"paradigm": "memoization", "reason": "Top-down DP is concise and computes only reachable states."}
