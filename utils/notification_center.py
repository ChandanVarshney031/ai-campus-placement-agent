"""Unified toast notification queue with severity, dedupe, and aria-live rules.

Replaces scattered alert() and banner patterns with a single structured
notification queue supporting success/error/warning/info variants.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import secrets
from typing import Any, Dict, List, Optional


class NotificationSeverity(str, Enum):
    SUCCESS = "success"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


DEFAULT_AUTO_DISMISS_MS: Dict[NotificationSeverity, Optional[int]] = {
    NotificationSeverity.SUCCESS: 4000,
    NotificationSeverity.INFO: 5000,
    NotificationSeverity.WARNING: 7000,
    NotificationSeverity.ERROR: None,  # Persist until dismissed
}


@dataclass(frozen=True)
class ToastNotification:
    """Single toast notification payload ready for frontend rendering."""

    toast_id: str
    severity: NotificationSeverity
    message: str
    action_label: str = ""
    action_url: str = ""
    aria_live: str = "polite"
    auto_dismiss_ms: Optional[int] = 4000
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["severity"] = self.severity.value
        return payload


class NotificationQueue:
    """Deduplicating in-memory toast notification queue."""

    def __init__(self, max_items: int = 5) -> None:
        self._max_items = max(1, int(max_items))
        self._items: List[ToastNotification] = []

    def push(
        self,
        severity: NotificationSeverity,
        message: str,
        action_label: str = "",
        action_url: str = "",
    ) -> ToastNotification:
        clean_msg = message.strip()
        for existing in self._items:
            if existing.severity == severity and existing.message == clean_msg:
                return existing

        aria_live = "assertive" if severity == NotificationSeverity.ERROR else "polite"
        toast = ToastNotification(
            toast_id=f"TST-{secrets.token_hex(4).upper()}",
            severity=severity,
            message=clean_msg,
            action_label=action_label.strip(),
            action_url=action_url.strip(),
            aria_live=aria_live,
            auto_dismiss_ms=DEFAULT_AUTO_DISMISS_MS[severity],
        )
        self._items.append(toast)
        if len(self._items) > self._max_items:
            self._items = self._items[-self._max_items :]
        return toast

    def dismiss(self, toast_id: str) -> bool:
        before = len(self._items)
        self._items = [t for t in self._items if t.toast_id != toast_id]
        return len(self._items) < before

    def list_all(self) -> List[Dict[str, Any]]:
        return [t.to_dict() for t in self._items]
