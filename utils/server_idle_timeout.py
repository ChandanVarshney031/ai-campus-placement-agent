"""Server-enforced idle session timeout and token rotation helper (#2765)."""

from __future__ import annotations

import secrets
import time
from typing import MutableMapping

DEFAULT_IDLE_TIMEOUT_SECONDS = 1800


def is_session_idle_expired(
    session_store: MutableMapping[str, object],
    *,
    now: float | None = None,
    timeout_seconds: int = DEFAULT_IDLE_TIMEOUT_SECONDS,
) -> bool:
    """Returns True when the server-tracked `last_activity` exceeds `timeout_seconds`."""
    current = time.time() if now is None else float(now)
    raw = session_store.get("last_activity")
    if raw is None:
        session_store["last_activity"] = current
        return False
    try:
        elapsed = current - float(raw)
    except (TypeError, ValueError):
        session_store["last_activity"] = current
        return False
    return elapsed > max(60, int(timeout_seconds))


def rotate_session_token(session_store: MutableMapping[str, object], *, now: float | None = None) -> str:
    """Rotates the opaque server-side session token and refreshes `last_activity`."""
    token = secrets.token_urlsafe(32)
    session_store["session_token"] = token
    session_store["last_activity"] = time.time() if now is None else float(now)
    return token
