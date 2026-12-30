"""Dirty-form unsaved-changes guard helpers for multi-field forms.

Tracks field-level changes against baseline snapshots and supports opt-out
for autosaved forms before triggering leave-page confirmations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class DirtyFormGuard:
    """Tracks whether a multi-field form has unsaved edits."""

    form_id: str
    baseline: Dict[str, Any] = field(default_factory=dict)
    current: Dict[str, Any] = field(default_factory=dict)
    autosave_enabled: bool = False

    def update_field(self, field_name: str, value: Any) -> None:
        self.current[field_name] = value

    def changed_fields(self) -> List[str]:
        all_keys = set(self.baseline.keys()) | set(self.current.keys())
        return sorted(k for k in all_keys if self.baseline.get(k) != self.current.get(k))

    def is_dirty(self) -> bool:
        return len(self.changed_fields()) > 0

    def should_warn_on_leave(self) -> bool:
        if self.autosave_enabled:
            return False
        return self.is_dirty()

    def mark_saved(self) -> None:
        self.baseline = dict(self.current)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "form_id": self.form_id,
            "is_dirty": self.is_dirty(),
            "should_warn_on_leave": self.should_warn_on_leave(),
            "changed_fields": self.changed_fields(),
            "autosave_enabled": self.autosave_enabled,
        }
