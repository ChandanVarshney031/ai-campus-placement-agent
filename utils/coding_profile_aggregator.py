"""Coding-profile aggregator normalizing LeetCode, Codeforces, AtCoder, and HackerRank stats."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable


SUPPORTED_PLATFORMS = ("leetcode", "codeforces", "atcoder", "hackerrank")


@dataclass(frozen=True)
class PlatformStats:
    platform: str
    handle: str
    solved_count: int
    rating: int = 0


def aggregate_coding_profiles(profiles: Iterable[PlatformStats]) -> Dict[str, object]:
    normalized: Dict[str, Dict[str, object]] = {}
    total_solved = 0
    best_rating = 0
    for p in profiles:
        key = p.platform.strip().lower()
        if key not in SUPPORTED_PLATFORMS:
            continue
        solved = max(0, int(p.solved_count))
        rating = max(0, int(p.rating))
        normalized[key] = {
            "handle": p.handle.strip(),
            "solved_count": solved,
            "rating": rating,
        }
        total_solved += solved
        best_rating = max(best_rating, rating)
    return {
        "platforms": normalized,
        "platform_count": len(normalized),
        "total_solved": total_solved,
        "peak_rating": best_rating,
    }
