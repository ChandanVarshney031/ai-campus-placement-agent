"""
Weekly-Commitment Tracker with Accountability Partner Sharing.

Provides:
- Weekly commitment definition (goal, target count, unit, partner email)
- Progress tracking and completion celebration state
- Accountability partner invitation & shared progress view
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection


class CommitmentError(Exception):
    """Domain error with HTTP status code for weekly-commitment tracker."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS weekly_commitments (
            commitment_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            share_token TEXT NOT NULL UNIQUE,
            goal_title TEXT NOT NULL,
            target_count INTEGER NOT NULL DEFAULT 5,
            completed_count INTEGER NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT 'problems',
            partner_email TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def create_commitment(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    goal_title = str(payload.get("goal_title") or "").strip()
    if not goal_title:
        raise CommitmentError("goal_title is required.", 400)

    target_count = max(1, min(100, int(payload.get("target_count", 5))))
    unit = str(payload.get("unit") or "problems").strip()[:30]
    partner_email = str(payload.get("partner_email") or "").strip()[:150]

    commitment_id = f"cmt-{uuid.uuid4().hex[:10]}"
    share_token = uuid.uuid4().hex[:12]
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO weekly_commitments (
                commitment_id, user_id, share_token, goal_title,
                target_count, completed_count, unit, partner_email, created_at
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (commitment_id, user_id, share_token, goal_title[:150], target_count, unit, partner_email, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {"commitment_id": commitment_id, "share_token": share_token, "goal_title": goal_title}


def increment_commitment_progress(user_id: str, commitment_id: str, delta: int = 1) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM weekly_commitments WHERE commitment_id = ? AND user_id = ?",
            (commitment_id, user_id),
        ).fetchone()
        if not row:
            raise CommitmentError("Commitment not found.", 404)
        new_count = max(0, int(row["completed_count"]) + int(delta))
        conn.execute(
            "UPDATE weekly_commitments SET completed_count = ? WHERE commitment_id = ?",
            (new_count, commitment_id),
        )
        conn.commit()
        celebrate = new_count >= int(row["target_count"])
        return {"commitment_id": commitment_id, "completed_count": new_count, "celebrate": celebrate}
    finally:
        conn.close()


def list_commitments(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM weekly_commitments WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            pct = min(100, round((int(r["completed_count"]) / max(1, int(r["target_count"]))) * 100))
            out.append({
                **dict(r),
                "progress_pct": pct,
                "celebrate": int(r["completed_count"]) >= int(r["target_count"]),
            })
        return out
    finally:
        conn.close()


def get_shared_commitment(share_token: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        r = conn.execute(
            "SELECT * FROM weekly_commitments WHERE share_token = ?",
            (share_token,),
        ).fetchone()
        if not r:
            raise CommitmentError("Shared commitment not found.", 404)
        pct = min(100, round((int(r["completed_count"]) / max(1, int(r["target_count"]))) * 100))
        return {
            "goal_title": r["goal_title"],
            "completed_count": r["completed_count"],
            "target_count": r["target_count"],
            "unit": r["unit"],
            "progress_pct": pct,
            "celebrate": int(r["completed_count"]) >= int(r["target_count"]),
        }
    finally:
        conn.close()
