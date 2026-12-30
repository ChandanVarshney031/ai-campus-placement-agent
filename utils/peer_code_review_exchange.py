"""Peer code-review exchange queue matching submissions to reviewers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class ReviewSubmission:
    submission_id: str
    author_id: str
    language: str


def match_peer_reviewer(submission: ReviewSubmission, available_reviewers: List[Dict[str, str]]) -> str | None:
    target_lang = submission.language.strip().lower()
    for reviewer in available_reviewers:
        if reviewer.get("user_id") == submission.author_id:
            continue
        if reviewer.get("language", "").strip().lower() == target_lang:
            return reviewer.get("user_id")
    return None
