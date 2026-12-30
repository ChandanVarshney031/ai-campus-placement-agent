"""Collaborative note-taking store with shared highlights."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class SharedHighlight:
    highlight_id: str
    doc_id: str
    author_id: str
    excerpt: str
    note: str = ""


class SharedHighlightsStore:
    def __init__(self) -> None:
        self._items: Dict[str, SharedHighlight] = {}

    def add(self, item: SharedHighlight) -> None:
        self._items[item.highlight_id] = item

    def list_for_doc(self, doc_id: str) -> List[SharedHighlight]:
        return [h for h in self._items.values() if h.doc_id == doc_id]
