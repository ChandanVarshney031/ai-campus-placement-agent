"""Lightweight practice-engine registry to reduce blueprint boilerplate.

Registers practice engines by slug with timer and question-source metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class PracticeEngineSpec:
    slug: str
    title: str
    question_source: str
    default_minutes: int = 20


class PracticeEngineRegistry:
    """In-memory registry for modular practice engines."""

    def __init__(self) -> None:
        self._engines: Dict[str, PracticeEngineSpec] = {}

    def register(self, spec: PracticeEngineSpec) -> None:
        self._engines[spec.slug.strip().lower()] = spec

    def get(self, slug: str) -> PracticeEngineSpec | None:
        return self._engines.get(slug.strip().lower())

    def list_all(self) -> List[PracticeEngineSpec]:
        return [self._engines[k] for k in sorted(self._engines.keys())]
