"""Public Help Center / documentation article search and feedback helpers.

Indexes tool documentation articles, supports keyword search, and tracks
helpful/not-helpful feedback counts to prioritize docs improvements.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class HelpArticle:
    """Single searchable Help Center documentation article."""

    article_id: str
    title: str
    category: str
    summary: str
    url: str
    keywords: List[str] = field(default_factory=list)
    helpful_yes: int = 0
    helpful_no: int = 0

    @property
    def helpful_ratio(self) -> float:
        total = self.helpful_yes + self.helpful_no
        return round((self.helpful_yes / total) * 100.0, 1) if total > 0 else 0.0

    def record_feedback(self, helpful: bool) -> None:
        if helpful:
            self.helpful_yes += 1
        else:
            self.helpful_no += 1

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["helpful_ratio_pct"] = self.helpful_ratio
        return payload


def search_help_articles(
    articles: List[HelpArticle],
    query: str = "",
    category: str = "",
) -> List[Dict[str, Any]]:
    """Search help articles by title, summary, category, and keywords."""
    q = query.strip().lower()
    cat = category.strip().lower()
    results: List[Dict[str, Any]] = []
    for art in articles:
        if cat and art.category.lower() != cat:
            continue
        haystack = " ".join([art.title, art.summary, art.category, *art.keywords]).lower()
        if not q or q in haystack:
            results.append(art.to_dict())
    results.sort(key=lambda a: (-float(a["helpful_ratio_pct"]), a["title"]))
    return results
