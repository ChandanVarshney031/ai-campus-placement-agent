"""Long-text truncation and clamp helpers for cards, cells, and previews."""
from __future__ import annotations


def clamp_text(text: str | None, max_chars: int = 120, ellipsis: str = "...") -> str:
    if not text:
        return ""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    cutoff = max(0, max_chars - len(ellipsis))
    return cleaned[:cutoff].rstrip() + ellipsis
