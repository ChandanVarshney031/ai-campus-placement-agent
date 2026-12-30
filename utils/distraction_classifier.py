"""Distraction-source classifier categorizing common study blockers."""
from __future__ import annotations

from typing import Dict, List


CATEGORY_KEYWORDS: Dict[str, tuple[str, ...]] = {
    "social_media": ("instagram", "youtube", "reddit", "twitter", "x.com", "tiktok"),
    "messaging": ("whatsapp", "telegram", "discord", "slack", "notification"),
    "fatigue": ("sleepy", "tired", "exhausted", "burnout", "headache"),
    "environment": ("noise", "loud", "interrupted", "roommate"),
}


def classify_distraction(note: str) -> Dict[str, object]:
    lowered = note.lower()
    matches: List[str] = [
        cat for cat, keywords in CATEGORY_KEYWORDS.items()
        if any(kw in lowered for kw in keywords)
    ]
    return {"category": matches[0] if matches else "other", "matched_categories": matches}
