"""Autosave / last-saved state machine helpers for editable forms.

Tracks dirty -> saving -> saved/error states and formats user-facing labels
with conflict warnings for stale revisions.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional


class SaveState(str, Enum):
    CLEAN = "clean"
    DIRTY = "dirty"
    SAVING = "saving"
    SAVED = "saved"
    ERROR = "error"
    CONFLICT = "conflict"


@dataclass
class FormSaveStatus:
    """Tracks persistence status and revision version for one editable form."""

    form_id: str
    state: SaveState = SaveState.CLEAN
    revision: int = 0
    last_saved_at: Optional[str] = None
    error_message: str = ""

    def mark_dirty(self) -> None:
        self.state = SaveState.DIRTY
        self.error_message = ""

    def mark_saving(self) -> None:
        self.state = SaveState.SAVING
        self.error_message = ""

    def mark_saved(self, server_revision: Optional[int] = None, now: Optional[datetime] = None) -> None:
        self.state = SaveState.SAVED
        self.revision = (self.revision + 1) if server_revision is None else int(server_revision)
        ts = now or datetime.now(timezone.utc)
        self.last_saved_at = ts.isoformat()
        self.error_message = ""

    def mark_error(self, message: str) -> None:
        self.state = SaveState.ERROR
        self.error_message = message.strip()

    def check_conflict(self, incoming_revision: int) -> bool:
        if int(incoming_revision) != self.revision:
            self.state = SaveState.CONFLICT
            self.error_message = "A newer version was saved elsewhere. Refresh before overwriting."
            return True
        return False

    def display_label(self) -> str:
        if self.state == SaveState.DIRTY:
            return "Unsaved changes"
        if self.state == SaveState.SAVING:
            return "Saving..."
        if self.state == SaveState.SAVED:
            return "Saved"
        if self.state == SaveState.ERROR:
            return f"Save failed: {self.error_message}" if self.error_message else "Save failed"
        if self.state == SaveState.CONFLICT:
            return "Conflict detected — newer version exists"
        return "Up to date"

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["state"] = self.state.value
        payload["display_label"] = self.display_label()
        return payload
