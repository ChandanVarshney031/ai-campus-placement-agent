"""Structured audit logger for sensitive actions (#2772)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

audit_logger = logging.getLogger("security.audit")


def record_sensitive_action(
    *,
    action: str,
    actor_id: Optional[str],
    target_id: Optional[str] = None,
    metadata: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Builds and logs a structured JSON audit record for sensitive operations."""
    event: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": str(action or "").strip(),
        "actor_id": str(actor_id) if actor_id is not None else None,
        "target_id": str(target_id) if target_id is not None else None,
        "metadata": dict(metadata or {}),
    }
    audit_logger.info(json.dumps(event, sort_keys=True, default=str))
    return event
