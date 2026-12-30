"""Peer-rating aggregator for peer-review and mentorship quality scores."""
from __future__ import annotations

from typing import Dict, List


def summarize_peer_ratings(ratings: List[int]) -> Dict[str, object]:
    if not ratings:
        return {"count": 0, "average": 0.0, "tier": "unrated"}
    clamped = [max(1, min(5, r)) for r in ratings]
    avg = round(sum(clamped) / len(clamped), 2)
    tier = "top_rated" if avg >= 4.5 else ("reliable" if avg >= 3.5 else "needs_improvement")
    return {"count": len(clamped), "average": avg, "tier": tier}
