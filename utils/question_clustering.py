"""Company-specific interview question clustering and deduplication helpers.

Normalizes submitted questions and groups near-duplicates to compute frequency
counts for canonical company question banks.
"""

from __future__ import annotations

import re
from typing import Dict, List


def normalize_question(text: str) -> str:
    """Normalize a question string into a lowercase punctuation-free key."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", "", text.lower())).strip()


def cluster_questions(questions: List[str]) -> List[Dict[str, object]]:
    """Group identical normalized questions and return ranked canonical clusters."""
    buckets: Dict[str, Dict[str, object]] = {}
    for raw in questions:
        cleaned = raw.strip()
        if not cleaned:
            continue
        key = normalize_question(cleaned)
        if not key:
            continue
        if key not in buckets:
            buckets[key] = {"canonical": cleaned, "count": 0}
        buckets[key]["count"] = int(buckets[key]["count"]) + 1

    ranked = sorted(buckets.values(), key=lambda item: (-int(item["count"]), str(item["canonical"])))
    return ranked
