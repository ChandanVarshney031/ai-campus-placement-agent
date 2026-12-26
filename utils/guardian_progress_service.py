"""
Parent / Guardian Progress View Service.
========================================
Provides tokenized, revocable read-only share links for parents/guardians
with a strict field whitelist, weekly auto-summary opt-in, and culturally
appropriate milestone celebrations.
"""

from datetime import datetime, timezone
import secrets
from typing import Any, Dict, Optional
from utils.database import get_db_connection, get_student_streak

GUARDIAN_ALLOWED_FIELDS = {
    "student_display_name",
    "current_streak",
    "longest_streak",
    "total_active_days",
    "readiness_milestone",
    "celebration_message",
    "weekly_summary_enabled",
    "last_updated",
}


def _ensure_guardian_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS guardian_share_links (
            token TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            guardian_label TEXT NOT NULL DEFAULT 'Family',
            weekly_summary_enabled INTEGER NOT NULL DEFAULT 0,
            is_revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            revoked_at TEXT
        )
        """
    )
    conn.commit()


def _build_milestone_celebration(streak: Dict[str, Any]) -> Dict[str, str]:
    cur = int(streak.get("current_streak") or 0)
    total = int(streak.get("total_active_days") or 0)
    if cur >= 30:
        return {
            "readiness_milestone": "30-Day Dedication Milestone",
            "celebration_message": "Wonderful consistency! Over 30 days of steady placement preparation.",
        }
    if cur >= 7:
        return {
            "readiness_milestone": "7-Day Consistency Milestone",
            "celebration_message": "Great momentum! A full week of dedicated daily preparation.",
        }
    if total >= 1:
        return {
            "readiness_milestone": "Active Preparation",
            "celebration_message": "Building strong habits step by step toward campus placements.",
        }
    return {
        "readiness_milestone": "Getting Started",
        "celebration_message": "Preparation journey initialized and ready to begin.",
    }


def create_guardian_share_link(
    student_id: str,
    guardian_label: str = "Family",
    weekly_summary_enabled: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    token = f"grd-{secrets.token_urlsafe(20)}"
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection(db_path) as conn:
        _ensure_guardian_table(conn)
        conn.execute(
            """
            INSERT INTO guardian_share_links (
                token, student_id, guardian_label, weekly_summary_enabled, is_revoked, created_at
            ) VALUES (?, ?, ?, ?, 0, ?)
            """,
            (token, student_id.strip(), (guardian_label or "Family").strip(), 1 if weekly_summary_enabled else 0, now_iso),
        )
        conn.commit()
    return {
        "token": token,
        "guardian_label": (guardian_label or "Family").strip(),
        "weekly_summary_enabled": bool(weekly_summary_enabled),
        "created_at": now_iso,
    }


def revoke_guardian_share_link(
    token: str,
    student_id: str,
    db_path: Optional[str] = None,
) -> bool:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection(db_path) as conn:
        _ensure_guardian_table(conn)
        cur = conn.execute(
            """
            UPDATE guardian_share_links
            SET is_revoked = 1, revoked_at = ?
            WHERE token = ? AND student_id = ? AND is_revoked = 0
            """,
            (now_iso, token.strip(), student_id.strip()),
        )
        conn.commit()
        return cur.rowcount > 0


def get_guardian_progress_by_token(
    token: str,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with get_db_connection(db_path) as conn:
        _ensure_guardian_table(conn)
        row = conn.execute(
            """
            SELECT token, student_id, guardian_label, weekly_summary_enabled, is_revoked, created_at
            FROM guardian_share_links
            WHERE token = ?
            """,
            (token.strip(),),
        ).fetchone()
    if not row:
        return None
    rec = dict(row)
    if rec.get("is_revoked"):
        return None

    streak = get_student_streak(rec["student_id"], db_path=db_path)
    milestone = _build_milestone_celebration(streak)
    raw_payload = {
        "student_display_name": rec["student_id"],
        "current_streak": int(streak.get("current_streak") or 0),
        "longest_streak": int(streak.get("longest_streak") or 0),
        "total_active_days": int(streak.get("total_active_days") or 0),
        "readiness_milestone": milestone["readiness_milestone"],
        "celebration_message": milestone["celebration_message"],
        "weekly_summary_enabled": bool(rec.get("weekly_summary_enabled")),
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    return {k: v for k, v in raw_payload.items() if k in GUARDIAN_ALLOWED_FIELDS}
