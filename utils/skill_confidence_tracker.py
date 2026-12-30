"""Skill confidence rating and interview revision prioritization helper.

Lets students rate detected skills on a 1-5 confidence scale, marks unrated
skills clearly, ranks skills by target-role importance and low confidence,
links priority skills to practice features, and supports JSON export/restore.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from typing import Any, Dict, List, Optional


DEFAULT_PRACTICE_LINKS: Dict[str, str] = {
    "python": "/coding-practice",
    "sql": "/coding-practice",
    "dsa": "/coding-practice",
    "system design": "/interview",
    "communication": "/interview",
    "aptitude": "/aptitude",
}


@dataclass(frozen=True)
class SkillConfidenceItem:
    """Single detected skill with optional 1-5 student confidence rating."""

    skill: str
    importance: int = 3  # 1 (low) to 5 (critical for target role)
    confidence: Optional[int] = None  # 1-5, or None if not set

    @property
    def status(self) -> str:
        if self.confidence is None:
            return "not set"
        return f"{self.confidence}/5"

    def priority_score(self) -> float:
        """Higher score = higher importance and lower confidence (rank first)."""
        imp = min(5, max(1, int(self.importance)))
        effective_conf = 0 if self.confidence is None else min(5, max(1, int(self.confidence)))
        return round(imp * (6 - effective_conf), 2)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["status"] = self.status
        payload["priority_score"] = self.priority_score()
        payload["practice_url"] = DEFAULT_PRACTICE_LINKS.get(
            self.skill.strip().lower(), "/interview"
        )
        return payload


def rank_skills_for_revision(
    items: List[SkillConfidenceItem],
) -> List[Dict[str, Any]]:
    """Rank skills so higher importance and lower/unset confidence appear first."""
    ranked = sorted(
        items,
        key=lambda item: (
            -item.priority_score(),
            item.confidence if item.confidence is not None else -1,
            item.skill.lower(),
        ),
    )
    return [item.to_dict() for item in ranked]


def export_ratings_json(items: List[SkillConfidenceItem]) -> str:
    """Serialize skill confidence ratings to a formatted JSON string."""
    payload = [
        {"skill": i.skill, "importance": i.importance, "confidence": i.confidence}
        for i in items
    ]
    return json.dumps(payload, indent=2)


def restore_ratings_json(raw_json: str) -> List[SkillConfidenceItem]:
    """Restore skill confidence items from a previously exported JSON string."""
    data = json.loads(raw_json)
    if not isinstance(data, list):
        raise ValueError("Expected a JSON list of skill confidence objects.")
    restored: List[SkillConfidenceItem] = []
    for entry in data:
        if not isinstance(entry, dict) or not entry.get("skill"):
            continue
        raw_conf = entry.get("confidence")
        conf: Optional[int] = None
        if raw_conf is not None:
            conf = min(5, max(1, int(raw_conf)))
        imp = min(5, max(1, int(entry.get("importance", 3))))
        restored.append(SkillConfidenceItem(skill=str(entry["skill"]).strip(), importance=imp, confidence=conf))
    return restored
