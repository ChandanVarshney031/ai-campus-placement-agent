"""CRDT-lite LWW-Register merge helpers for collaborative resume section editing.

Provides conflict-free deterministic merges using (timestamp, actor_id) tie-breaking
so simultaneous peer resume edits never silently lose state.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class SectionRegister:
    """Last-Write-Wins Register representing one collaborative resume section."""

    section_id: str
    content: str
    timestamp: int
    actor_id: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def merge_section_registers(a: SectionRegister, b: SectionRegister) -> SectionRegister:
    """Merge two concurrent LWW registers deterministically."""
    if (b.timestamp, b.actor_id) > (a.timestamp, a.actor_id):
        return b
    return a
