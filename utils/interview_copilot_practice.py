"""Practice-mode interview copilot story matcher (consent-first, opt-in).

Matches live prompt keywords against a student's own verified STAR stories.
Restricted to practice mode by default.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class VerifiedStory:
    story_id: str
    title: str
    tags: List[str] = field(default_factory=list)
    summary: str = ""


def suggest_stories_for_prompt(
    prompt_text: str,
    stories: List[VerifiedStory],
    mode: str = "practice",
    consent_granted: bool = False,
    limit: int = 3,
) -> Dict[str, object]:
    """Suggest matching verified stories only when consent is explicitly granted."""
    if not consent_granted:
        return {"allowed": False, "reason": "explicit_consent_required", "suggestions": []}
    if mode.strip().lower() not in ("practice", "mock"):
        return {"allowed": False, "reason": "practice_mode_only", "suggestions": []}

    words = {w.strip(".,!?;:").lower() for w in prompt_text.split() if len(w) > 2}
    scored = []
    for story in stories:
        tag_set = {t.lower() for t in story.tags}
        overlap = len(words & tag_set)
        if overlap > 0:
            scored.append((overlap, story))
    scored.sort(key=lambda pair: (-pair[0], pair[1].story_id))
    return {
        "allowed": True,
        "mode": mode,
        "suggestions": [
            {"story_id": s.story_id, "title": s.title, "summary": s.summary, "matches": c}
            for c, s in scored[: max(1, limit)]
        ],
    }
