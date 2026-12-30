"""Optimistic UI mutation state and rollback helpers for tracker and checklists.

Applies local state updates immediately with pending flags and provides clean
rollback or server-conflict reconciliation on failed mutations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Generic, TypeVar


T = TypeVar("T")


@dataclass
class OptimisticEntry(Generic[T]):
    """Wraps a mutable item with previous snapshot for rollback on failure."""

    item_id: str
    committed_value: T
    current_value: T
    pending: bool = False
    version: int = 0
    error_message: str = ""

    def apply_optimistic(self, new_value: T) -> None:
        self.current_value = new_value
        self.pending = True
        self.error_message = ""

    def confirm(self, server_value: T | None = None, server_version: int | None = None) -> None:
        if server_value is not None:
            self.committed_value = server_value
            self.current_value = server_value
        else:
            self.committed_value = self.current_value
        self.version = (self.version + 1) if server_version is None else int(server_version)
        self.pending = False
        self.error_message = ""

    def rollback(self, error_message: str = "Update failed — reverted.") -> None:
        self.current_value = self.committed_value
        self.pending = False
        self.error_message = error_message.strip()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
