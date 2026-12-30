"""
Weekly-Review Generator from Activity Data.

Provides:
- Auto-populated weekly activity summary (DSA problems, OA mocks, study debriefs, habit check-ins)
- Structured reflection prompts (wins, bottlenecks, priorities)
- Plan carry-over items for next week
- Shareable summary link
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection


class WeeklyReviewError(Exception):
    """Domain error with HTTP status code for weekly-review generator."""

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
        CREATE TABLE IF NOT EXISTS weekly_reviews (
            review_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            share_token TEXT NOT NULL UNIQUE,
            week_label TEXT NOT NULL,
            activity_json TEXT NOT NULL,
            wins TEXT NOT NULL DEFAULT '',
            bottlenecks TEXT NOT NULL DEFAULT '',
            carry_over_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _safe_count(conn: sqlite3.Connection, table: str, user_id: str) -> int:
    try:
        row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM {table} WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return int(row["cnt"]) if row else 0
    except sqlite3.OperationalError:
        return 0


def aggregate_weekly_activity(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        return {
            "dsa_problems_reviewed": _safe_count(conn, "dsa_pattern_progress", user_id),
            "oa_mocks_completed": _safe_count(conn, "oa_mock_attempts", user_id),
            "study_debriefs_logged": _safe_count(conn, "study_session_debriefs", user_id),
            "habit_intentions_active": _safe_count(conn, "habit_intentions", user_id),
        }
    finally:
        conn.close()


def save_weekly_review(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    week_label = str(payload.get("week_label") or datetime.now(timezone.utc).strftime("%Y-W%W")).strip()
    wins = str(payload.get("wins") or "").strip()[:1000]
    bottlenecks = str(payload.get("bottlenecks") or "").strip()[:1000]
    carry_over = payload.get("carry_over") or []
    if isinstance(carry_over, str):
        carry_over = [line.strip() for line in carry_over.splitlines() if line.strip()]

    activity = aggregate_weekly_activity(user_id)
    review_id = f"wrev-{uuid.uuid4().hex[:10]}"
    share_token = uuid.uuid4().hex[:12]
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO weekly_reviews (
                review_id, user_id, share_token, week_label, activity_json,
                wins, bottlenecks, carry_over_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                user_id,
                share_token,
                week_label,
                json.dumps(activity),
                wins,
                bottlenecks,
                json.dumps(carry_over),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "review_id": review_id,
        "share_token": share_token,
        "week_label": week_label,
        "activity": activity,
        "highlights": extract_automated_highlights(activity),
        "wins": wins,
        "bottlenecks": bottlenecks,
        "carry_over": carry_over,
        "created_at": now_iso,
    }


def extract_automated_highlights(activity: Dict[str, Any]) -> List[str]:
    highlights: List[str] = []
    if activity.get("dsa_problems_reviewed", 0) > 0:
        highlights.append(f"Reviewed {activity['dsa_problems_reviewed']} DSA pattern problems.")
    if activity.get("oa_mocks_completed", 0) > 0:
        highlights.append(f"Completed {activity['oa_mocks_completed']} full-length OA mock(s).")
    if activity.get("study_debriefs_logged", 0) > 0:
        highlights.append(f"Logged {activity['study_debriefs_logged']} structured study debrief(s).")
    if activity.get("habit_intentions_active", 0) > 0:
        highlights.append(f"Maintained {activity['habit_intentions_active']} active habit-stacking intention(s).")
    if not highlights:
        highlights.append("Baseline week initialized — complete your first DSA or OA mock to unlock highlights.")
    return highlights


def export_weekly_review_markdown(review_id: str) -> str:
    conn = _get_conn()
    try:
        r = conn.execute("SELECT * FROM weekly_reviews WHERE review_id = ?", (review_id,)).fetchone()
        if not r:
            raise WeeklyReviewError("Weekly review not found.", 404)
        activity = json.loads(r["activity_json"])
        highlights = extract_automated_highlights(activity)
        carry_over = json.loads(r["carry_over_json"])
        lines = [
            f"# Weekly Review — {r['week_label']}",
            "",
            "## Automated Highlights",
            *[f"- {h}" for h in highlights],
            "",
            "## Wins",
            r["wins"] or "_None recorded_",
            "",
            "## Bottlenecks",
            r["bottlenecks"] or "_None recorded_",
            "",
            "## Carry-Over Priorities",
            *([f"- {c}" for c in carry_over] or ["_None_"]),
            "",
        ]
        return "\n".join(lines)
    finally:
        conn.close()


def list_weekly_reviews(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM weekly_reviews WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "review_id": r["review_id"],
                "share_token": r["share_token"],
                "week_label": r["week_label"],
                "activity": json.loads(r["activity_json"]),
                "wins": r["wins"],
                "bottlenecks": r["bottlenecks"],
                "carry_over": json.loads(r["carry_over_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def get_shared_weekly_review(share_token: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        r = conn.execute(
            "SELECT * FROM weekly_reviews WHERE share_token = ?",
            (share_token,),
        ).fetchone()
        if not r:
            raise WeeklyReviewError("Shared weekly review not found.", 404)
        return {
            "review_id": r["review_id"],
            "week_label": r["week_label"],
            "activity": json.loads(r["activity_json"]),
            "wins": r["wins"],
            "bottlenecks": r["bottlenecks"],
            "carry_over": json.loads(r["carry_over_json"]),
            "created_at": r["created_at"],
        }
    finally:
        conn.close()
