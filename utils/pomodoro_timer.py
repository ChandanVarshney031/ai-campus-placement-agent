"""
Pomodoro Timer with Automatic Session Logging.

Provides:
- Automatic session logging for completed & interrupted Pomodoro blocks
- Task-linking and interruption tagging
- Session-analytics dashboard in SQLite
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS pomodoro_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            linked_task TEXT NOT NULL,
            focus_minutes INTEGER NOT NULL DEFAULT 25,
            completed INTEGER NOT NULL DEFAULT 1,
            interruption_tag TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def log_pomodoro_session(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    linked_task = str(payload.get("linked_task") or "Focused Study").strip()[:150]
    focus_minutes = max(1, min(120, int(payload.get("focus_minutes", 25))))
    completed = 1 if payload.get("completed", True) else 0
    interruption_tag = str(payload.get("interruption_tag") or "").strip().lower()[:40]

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO pomodoro_sessions (
                session_id, user_id, linked_task, focus_minutes, completed, interruption_tag, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (f"pom-{uuid.uuid4().hex[:10]}", user_id, linked_task, focus_minutes, completed, interruption_tag, _utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()

    return get_pomodoro_dashboard(user_id)


def get_pomodoro_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM pomodoro_sessions WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    sessions = [dict(r) for r in rows]
    total_minutes = sum(int(s["focus_minutes"]) for s in sessions if s["completed"])
    completed_count = sum(1 for s in sessions if s["completed"])
    interrupted_count = len(sessions) - completed_count

    return {
        "sessions": sessions,
        "analytics": {
            "total_focus_minutes": total_minutes,
            "completed_count": completed_count,
            "interrupted_count": interrupted_count,
        },
    }
