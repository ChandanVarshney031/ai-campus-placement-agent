"""Learning-path deviation detector and re-routing suggestion engine."""
from __future__ import annotations

from typing import Dict, List, Set


def detect_path_deviation(
    planned_topics: List[str],
    completed_topics: Set[str],
    target_index: int,
) -> Dict[str, object]:
    expected = planned_topics[: max(0, min(target_index, len(planned_topics)))]
    missed = [t for t in expected if t not in completed_topics]
    on_track = len(missed) == 0
    return {
        "on_track": on_track,
        "missed_topics": missed,
        "reroute_next": missed[0] if missed else (
            planned_topics[target_index] if target_index < len(planned_topics) else None
        ),
    }
