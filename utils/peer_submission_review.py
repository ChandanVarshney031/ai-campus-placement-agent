"""Peer-review rubric scorer for code submissions and project drafts."""
from __future__ import annotations

from typing import Dict


def score_peer_review(correctness: int, readability: int, edge_cases: int, docs: int) -> Dict[str, object]:
    scores = [max(1, min(5, s)) for s in (correctness, readability, edge_cases, docs)]
    avg = round(sum(scores) / len(scores), 2)
    return {
        "correctness": scores[0],
        "readability": scores[1],
        "edge_cases": scores[2],
        "docs": scores[3],
        "overall": avg,
        "approved": avg >= 3.5,
    }
