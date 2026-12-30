"""Video tutorial library with chapter timestamps and transcript search.

Supports embedding 2-3 minute walkthroughs on tool pages, searching spoken
transcripts, and tracking basic view counts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class TutorialVideo:
    """Single short screencast tutorial for a platform tool."""

    video_id: str
    tool_id: str
    title: str
    video_url: str
    duration_seconds: int
    transcript: str = ""
    chapters: List[Dict[str, Any]] = field(default_factory=list)
    view_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def search_tutorials(
    catalog: List[TutorialVideo],
    query: str = "",
    tool_id: str = "",
) -> List[Dict[str, Any]]:
    """Search video tutorials by title, tool_id, or transcript keywords."""
    q = query.strip().lower()
    t_filter = tool_id.strip().lower()
    matches: List[Dict[str, Any]] = []
    for vid in catalog:
        if t_filter and vid.tool_id.lower() != t_filter:
            continue
        in_meta = not q or q in vid.title.lower() or q in vid.tool_id.lower()
        in_transcript = bool(q and q in vid.transcript.lower())
        if in_meta or in_transcript:
            row = vid.to_dict()
            row["matched_in_transcript"] = in_transcript
            matches.append(row)
    return matches


def record_tutorial_view(video: TutorialVideo) -> int:
    """Increment view count for a tutorial video."""
    video.view_count += 1
    return video.view_count
