"""Brag document builder for tracking wins, metrics, and resume bullets.

Stores quick-capture accomplishment entries and formats them into clean
Markdown review summaries.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class BragEntry:
    """Single logged accomplishment with impact metric and tags."""

    title: str
    impact: str
    date: str  # YYYY-MM-DD
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def format_brag_document_markdown(owner_name: str, entries: List[BragEntry]) -> str:
    """Render logged wins into a clean Markdown brag document."""
    lines = [f"# Brag Document — {owner_name.strip()}", ""]
    for entry in sorted(entries, key=lambda e: e.date, reverse=True):
        tag_str = f" ({', '.join(entry.tags)})" if entry.tags else ""
        lines.append(f"- **{entry.date}** — {entry.title}{tag_str}: {entry.impact}")
    return "\n".join(lines) + "\n"
