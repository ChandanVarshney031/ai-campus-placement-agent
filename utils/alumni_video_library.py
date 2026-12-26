"""Alumni video story library with searchable transcripts and recommendations.

Supports company/role tagging, transcript chapter search, watch-next
recommendations, and alumni contribution validation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set


@dataclass
class TranscriptChapter:
    title: str
    start_seconds: int
    text: str


@dataclass
class AlumniVideoStory:
    story_id: str
    title: str
    alumni_name: str
    company: str
    role: str
    embed_url: str
    duration_seconds: int
    tags: List[str] = field(default_factory=list)
    chapters: List[TranscriptChapter] = field(default_factory=list)


def search_stories(
    stories: List[AlumniVideoStory],
    query: str,
    company: str = "",
    role: str = "",
) -> List[Dict[str, object]]:
    """Search alumni stories by title, tags, company, role, and transcript text."""
    q = query.strip().lower()
    comp_filter = company.strip().lower()
    role_filter = role.strip().lower()
    results: List[Dict[str, object]] = []

    for story in stories:
        if comp_filter and story.company.lower() != comp_filter:
            continue
        if role_filter and role_filter not in story.role.lower():
            continue

        matching_chapters = [
            {"title": ch.title, "start_seconds": ch.start_seconds}
            for ch in story.chapters
            if q and (q in ch.title.lower() or q in ch.text.lower())
        ]
        meta_match = not q or (
            q in story.title.lower()
            or q in story.company.lower()
            or q in story.role.lower()
            or any(q in t.lower() for t in story.tags)
        )
        if meta_match or matching_chapters:
            results.append(
                {
                    "story_id": story.story_id,
                    "title": story.title,
                    "company": story.company,
                    "role": story.role,
                    "embed_url": story.embed_url,
                    "matching_chapters": matching_chapters,
                }
            )
    return results


def recommend_watch_next(
    current: AlumniVideoStory,
    catalog: List[AlumniVideoStory],
    limit: int = 3,
) -> List[AlumniVideoStory]:
    """Recommend related alumni stories sharing company, role, or tags."""
    current_tags: Set[str] = {t.lower() for t in current.tags}
    scored = []
    for item in catalog:
        if item.story_id == current.story_id:
            continue
        score = 0
        if item.company.lower() == current.company.lower():
            score += 3
        if item.role.lower() == current.role.lower():
            score += 2
        overlap = len(current_tags & {t.lower() for t in item.tags})
        score += overlap
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].story_id))
    return [item for _, item in scored[: max(0, limit)]]
