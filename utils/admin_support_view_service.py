"""
Admin Read-Only Student Support View & Audit Service (#2381)
============================================================
Allows administrators to inspect a student's dashboard in strict read-only
mode to reproduce reported issues without requesting screenshots.

Guarantees:
1. Only administrators may start support view mode.
2. A non-empty justification reason is mandatory before launching.
3. Every session (admin_id, student_id, reason, started_at, ended_at) is
   recorded in an immutable-append audit log (`admin_support_view_audit_logs`).
4. While read-only support mode is active, ALL HTTP write methods
   (`POST`, `PUT`, `PATCH`, `DELETE`) are blocked (`403`) except ending the
   support session itself.
"""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from typing import Any, Dict, List, MutableMapping, Optional

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

WRITE_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
EXEMPT_END_SESSION_PATHS = frozenset(
    {
        "/admin/support-view/end",
        "/api/admin/support-view/end",
    }
)
MIN_REASON_LEN = 5
MAX_REASON_LEN = 400
MAX_STUDENT_ID_LEN = 120
SESSION_KEY = "admin_support_view"


class SupportViewError(Exception):
    """Raised when support view validation or authorization fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS admin_support_view_audit_logs (
            id TEXT PRIMARY KEY,
            admin_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            started_at TEXT NOT NULL,
            ended_at TEXT DEFAULT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_support_audit_time ON admin_support_view_audit_logs(started_at DESC)"
    )
    return conn


def validate_support_reason(raw_reason: Any) -> str:
    """Requires a clear human-readable support reason (>= 5 characters)."""
    cleaned = re.sub(r"\s+", " ", str(raw_reason or "").strip())
    if len(cleaned) < MIN_REASON_LEN:
        raise SupportViewError(
            f"A support reason of at least {MIN_REASON_LEN} characters is required before viewing a student dashboard."
        )
    if len(cleaned) > MAX_REASON_LEN:
        raise SupportViewError(
            f"Support reason must be {MAX_REASON_LEN} characters or fewer."
        )
    return cleaned


def validate_target_student_id(raw_student_id: Any) -> str:
    cleaned = str(raw_student_id or "").strip()
    if not cleaned:
        raise SupportViewError("Target student ID is required.")
    if len(cleaned) > MAX_STUDENT_ID_LEN:
        raise SupportViewError(f"Target student ID must be {MAX_STUDENT_ID_LEN} characters or fewer.")
    return cleaned


def start_support_session(
    *,
    admin_id: str,
    student_id: str,
    reason: str,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Records a support view audit log entry and activates read-only mode on
    `session_store` if supplied.
    """
    clean_admin = str(admin_id or "").strip() or "admin"
    clean_student = validate_target_student_id(student_id)
    clean_reason = validate_support_reason(reason)

    session_id = f"sup_{uuid.uuid4().hex[:12]}"
    started_at = utc_now_iso()

    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO admin_support_view_audit_logs (
                id, admin_id, student_id, reason, status, started_at, ended_at
            )
            VALUES (?, ?, ?, ?, 'active', ?, NULL)
            """,
            (session_id, clean_admin, clean_student, clean_reason, started_at),
        )
        conn.commit()
    finally:
        conn.close()

    support_state: Dict[str, Any] = {
        "active": True,
        "read_only": True,
        "session_id": session_id,
        "admin_id": clean_admin,
        "student_id": clean_student,
        "reason": clean_reason,
        "started_at": started_at,
    }

    if session_store is not None:
        # Preserve original admin session identity so ending restores cleanly
        support_state["original_user_id"] = session_store.get("user_id")
        support_state["original_student_id"] = session_store.get("student_id")
        support_state["original_user_name"] = session_store.get("user_name")
        session_store[SESSION_KEY] = support_state
        session_store["user_id"] = clean_student
        session_store["student_id"] = clean_student
        session_store["user_name"] = f"Support View ({clean_student})"

    return support_state


def end_support_session(
    *,
    session_store: Optional[MutableMapping[str, Any]] = None,
    session_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Ends the active read-only support view session, marks `ended_at` in the
    audit log, and restores the administrator's prior session identity.
    """
    active = session_store.get(SESSION_KEY) if session_store is not None else None
    target_id = session_id or (active.get("session_id") if isinstance(active, dict) else None)
    ended_at = utc_now_iso()

    if target_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                UPDATE admin_support_view_audit_logs
                SET status = 'ended', ended_at = ?
                WHERE id = ? AND status = 'active'
                """,
                (ended_at, str(target_id)),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None and SESSION_KEY in session_store:
        saved = session_store.pop(SESSION_KEY)
        if isinstance(saved, dict):
            if saved.get("original_user_id") is not None:
                session_store["user_id"] = saved["original_user_id"]
            else:
                session_store.pop("user_id", None)
            if saved.get("original_student_id") is not None:
                session_store["student_id"] = saved["original_student_id"]
            else:
                session_store.pop("student_id", None)
            if saved.get("original_user_name") is not None:
                session_store["user_name"] = saved["original_user_name"]
            else:
                session_store.pop("user_name", None)
        return {"ended": True, "session_id": target_id, "ended_at": ended_at}

    return {"ended": bool(target_id), "session_id": target_id, "ended_at": ended_at}


def get_active_support_view(
    session_store: Optional[MutableMapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Returns active support view metadata for banner rendering, or None."""
    if session_store is None:
        return None
    state = session_store.get(SESSION_KEY)
    if isinstance(state, dict) and state.get("active"):
        return state
    return None


def is_write_request_blocked(
    method: str,
    path: str,
    session_store: Optional[MutableMapping[str, Any]],
) -> bool:
    """
    Returns True when a read-only support view session is active AND the incoming
    request uses a state-mutating HTTP method on any path other than ending the
    support view itself.
    """
    if not get_active_support_view(session_store):
        return False
    clean_method = str(method or "GET").strip().upper()
    if clean_method not in WRITE_HTTP_METHODS:
        return False
    clean_path = str(path or "/").split("?", 1)[0].rstrip("/") or "/"
    if clean_path in EXEMPT_END_SESSION_PATHS:
        return False
    return True


def get_support_view_audit_logs(
    *,
    student_id: Optional[str] = None,
    limit: int = 50,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Returns recorded support view audit log entries ordered newest-first."""
    conn = _get_db_connection(db_path=db_path)
    try:
        safe_limit = max(1, min(200, int(limit)))
        if student_id:
            rows = conn.execute(
                """
                SELECT id, admin_id, student_id, reason, status, started_at, ended_at
                FROM admin_support_view_audit_logs
                WHERE student_id = ?
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (str(student_id).strip(), safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, admin_id, student_id, reason, status, started_at, ended_at
                FROM admin_support_view_audit_logs
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    finally:
        conn.close()

    return [
        {
            "id": row["id"],
            "admin_id": row["admin_id"],
            "student_id": row["student_id"],
            "reason": row["reason"],
            "status": row["status"],
            "started_at": row["started_at"],
            "ended_at": row["ended_at"],
        }
        for row in rows
    ]
