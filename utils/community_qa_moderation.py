"""Community Q&A forum moderation and duplicate-question detection helpers."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable, List, Tuple


BLOCKED_PATTERNS = (
    re.compile(r"\b(buy now|free money|crypto giveaway|whatsapp \+?\d+)\b", re.I),
    re.compile(r"(https?://\S+){3,}", re.I),
)


@dataclass
class ForumPost:
    post_id: str
    title: str
    body: str
    author: str


@dataclass
class ModerationDecision:
    post_id: str
    approved: bool
    reasons: List[str]
    duplicate_of: str | None = None
    similarity: float = 0.0


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2}


def jaccard_similarity(a: str, b: str) -> float:
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def find_duplicate(post: ForumPost, existing: Iterable[ForumPost], threshold: float = 0.65) -> Tuple[str | None, float]:
    best_id: str | None = None
    best_score = 0.0
    candidate_text = f"{post.title} {post.body}"
    for other in existing:
        if other.post_id == post.post_id:
            continue
        score = jaccard_similarity(candidate_text, f"{other.title} {other.body}")
        if score >= threshold and score > best_score:
            best_score = score
            best_id = other.post_id
    return best_id, round(best_score, 4)


def moderate_post(post: ForumPost, existing: Iterable[ForumPost] = ()) -> ModerationDecision:
    reasons: List[str] = []
    combined = f"{post.title}\n{post.body}"
    for pat in BLOCKED_PATTERNS:
        if pat.search(combined):
            reasons.append("matched_spam_rule")
    if len(post.title.strip()) < 8:
        reasons.append("title_too_short")
    dup_id, sim = find_duplicate(post, existing)
    if dup_id is not None:
        reasons.append("possible_duplicate")
    return ModerationDecision(
        post_id=post.post_id,
        approved=len(reasons) == 0,
        reasons=reasons,
        duplicate_of=dup_id,
        similarity=sim,
    )
