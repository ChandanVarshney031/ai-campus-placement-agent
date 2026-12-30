"""Optimistic concurrency control for collaborative student notes."""
from __future__ import annotations

from dataclasses import dataclass


class ConcurrencyConflictError(RuntimeError):
    """Raised when a note update uses a stale version number."""


@dataclass
class VersionedNote:
    note_id: str
    content: str
    version: int = 1

    def update(self, new_content: str, expected_version: int) -> int:
        if expected_version != self.version:
            raise ConcurrencyConflictError(
                f"Expected version {expected_version}, but current version is {self.version}"
            )
        self.content = new_content
        self.version += 1
        return self.version
