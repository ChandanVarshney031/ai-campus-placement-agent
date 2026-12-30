"""Social cohort leaderboard helper with tie-safe ranking."""
from __future__ import annotations

from typing import Dict, List


def build_cohort_leaderboard(cohort_id: str, scores: Dict[str, int]) -> Dict[str, object]:
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    entries: List[Dict[str, object]] = [
        {"rank": idx + 1, "user_id": user_id, "score": score}
        for idx, (user_id, score) in enumerate(ranked)
    ]
    return {"cohort_id": cohort_id, "count": len(entries), "entries": entries}
