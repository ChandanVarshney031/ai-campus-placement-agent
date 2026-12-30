"""
Study-Streak Freeze Mechanic for Planned Breaks.

Streak Policy:
1. Students receive 2 freeze tokens by default (max 3).
2. Activating a freeze preserves the current streak during a planned break.
3. A 7-day cooldown applies between consecutive freeze activations.
4. Students can resume their active streak anytime with one click.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from db.connection import open_sqlite_connection

COOLDOWN_DAYS: int = 7


class StreakFreezeError(Exception):
    """Domain error with HTTP status code for streak freeze."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS study_streak_state (
            user_id TEXT PRIMARY KEY,
            current_streak INTEGER NOT NULL DEFAULT 5,
            freeze_tokens INTEGER NOT NULL DEFAULT 2,
            freezes_used INTEGER NOT NULL DEFAULT 0,
            is_frozen INTEGER NOT NULL DEFAULT 0,
            cooldown_until_iso TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _ensure_user_row(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM study_streak_state WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        now_iso = _utc_now().isoformat()
        conn.execute(
            """
            INSERT INTO study_streak_state (
                user_id, current_streak, freeze_tokens, freezes_used, is_frozen, cooldown_until_iso, updated_at
            ) VALUES (?, 5, 2, 0, 0, '', ?)
            """,
            (user_id, now_iso),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM study_streak_state WHERE user_id = ?", (user_id,)).fetchone()
    return row


def get_streak_status(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        r = _ensure_user_row(conn, user_id)
        return {
            "current_streak": r["current_streak"],
            "freeze_tokens": r["freeze_tokens"],
            "freezes_used": r["freezes_used"],
            "is_frozen": bool(r["is_frozen"]),
            "cooldown_until_iso": r["cooldown_until_iso"],
            "policy": [
                "2 freeze tokens granted by default (max 3).",
                f"{COOLDOWN_DAYS}-day cooldown between freeze activations.",
                "Freezing preserves your current streak during planned breaks.",
            ],
        }
    finally:
        conn.close()


def activate_streak_freeze(user_id: str) -> Dict[str, Any]:
    now = _utc_now()
    conn = _get_conn()
    try:
        r = _ensure_user_row(conn, user_id)
        if r["is_frozen"]:
            raise StreakFreezeError("Streak is already frozen.", 400)
        if r["freeze_tokens"] <= 0:
            raise StreakFreezeError("No freeze tokens remaining.", 400)
        if r["cooldown_until_iso"]:
            cd = datetime.fromisoformat(r["cooldown_until_iso"].replace("Z", "+00:00"))
            if now < cd:
                raise StreakFreezeError(f"Freeze is on cooldown until {cd.date().isoformat()}.", 409)

        cooldown_until = (now + timedelta(days=COOLDOWN_DAYS)).isoformat()
        conn.execute(
            """
            UPDATE study_streak_state
            SET freeze_tokens = freeze_tokens - 1,
                freezes_used = freezes_used + 1,
                is_frozen = 1,
                cooldown_until_iso = ?,
                updated_at = ?
            WHERE user_id = ?
            """,
            (cooldown_until, now.isoformat(), user_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_streak_status(user_id)


def resume_streak(user_id: str) -> Dict[str, Any]:
    now = _utc_now()
    conn = _get_conn()
    try:
        _ensure_user_row(conn, user_id)
        conn.execute(
            """
            UPDATE study_streak_state
            SET is_frozen = 0,
                current_streak = current_streak + 1,
                updated_at = ?
            WHERE user_id = ?
            """,
            (now.isoformat(), user_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_streak_status(user_id)
