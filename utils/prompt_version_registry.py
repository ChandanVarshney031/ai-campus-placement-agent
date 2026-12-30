"""Prompt registry and semantic versioning helpers for LLM calls."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class PromptVersion:
    name: str
    version: str
    template: str
    tags: tuple[str, ...] = field(default_factory=tuple)


class PromptVersionRegistry:
    def __init__(self) -> None:
        self._store: Dict[str, List[PromptVersion]] = {}

    def register(self, name: str, version: str, template: str, tags: tuple[str, ...] = ()) -> PromptVersion:
        entry = PromptVersion(name=name, version=version, template=template, tags=tags)
        self._store.setdefault(name, []).append(entry)
        return entry

    def get_latest(self, name: str) -> PromptVersion:
        versions = self._store.get(name)
        if not versions:
            raise KeyError(f"Prompt not registered: {name}")
        return versions[-1]

    def get_version(self, name: str, version: str) -> PromptVersion:
        for entry in self._store.get(name, []):
            if entry.version == version:
                return entry
        raise KeyError(f"Prompt {name}@{version} not found")
