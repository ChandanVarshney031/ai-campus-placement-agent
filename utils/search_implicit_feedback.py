"""Search implicit-feedback signal tracker (clicks and dwell time)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class ImplicitSignal:
    query: str
    doc_id: str
    clicked: bool
    dwell_seconds: float = 0.0


def score_implicit_signals(signals: List[ImplicitSignal]) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for sig in signals:
        boost = 0.0
        if sig.clicked:
            boost += 1.0
        if sig.dwell_seconds >= 30.0:
            boost += 1.5
        elif sig.dwell_seconds >= 10.0:
            boost += 0.5
        scores[sig.doc_id] = round(scores.get(sig.doc_id, 0.0) + boost, 3)
    return scores
