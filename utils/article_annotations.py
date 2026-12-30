"""Article annotation helpers for highlights and notes on prep guides."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class Annotation:
    annotation_id: str
    article_id: str
    quote: str
    note: str = ""
    color: str = "yellow"


class AnnotationStore:
    def __init__(self) -> None:
        self._items: Dict[str, Annotation] = {}

    def save(self, annotation: Annotation) -> None:
        self._items[annotation.annotation_id] = annotation

    def for_article(self, article_id: str) -> List[Annotation]:
        return [a for a in self._items.values() if a.article_id == article_id]

    def delete(self, annotation_id: str) -> bool:
        return self._items.pop(annotation_id, None) is not None
