"""Score component breakdown and 'why this?' explainer helpers.

Generates human-readable contribution summaries for composite scores.
"""

from __future__ import annotations

from typing import Dict, List


def build_score_explainer(components: Dict[str, float]) -> Dict[str, object]:
    """Build a structured breakdown highlighting strongest and weakest score drivers."""
    if not components:
        return {"strongest": None, "weakest": None, "drivers": []}

    drivers: List[Dict[str, object]] = [
        {"factor": k, "score": round(float(v), 2)}
        for k, v in components.items()
    ]
    drivers.sort(key=lambda item: -float(item["score"]))
    return {
        "strongest": drivers[0]["factor"],
        "weakest": drivers[-1]["factor"],
        "drivers": drivers,
    }
