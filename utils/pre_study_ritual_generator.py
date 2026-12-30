"""
Pre-Study Ritual Generator for Session Priming.

Provides:
- Ritual template library (Deep Focus, Mock Interview Warmup, Low-Energy Activation)
- Personalized suggestions based on energy & session type
- Ritual timer & adherence tracking
- Session-impact correlation (focus score with vs without ritual)
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

RITUAL_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "deep_focus": {
        "name": "Deep Focus 5-Min Prime",
        "duration_seconds": 300,
        "steps": [
            "Put phone in DND / another room",
            "Write down 1 concrete goal for this block",
            "Take 3 slow breaths and open only the target tab",
        ],
    },
    "mock_warmup": {
        "name": "Mock Interview Warmup",
        "duration_seconds": 180,
        "steps": [
            "Test mic/camera and posture",
            "Read your 30-second elevator pitch out loud",
            "Review 2 STAR story bullet points",
        ],
    },
    "low_energy": {
        "name": "Low-Energy Activation",
        "duration_seconds": 120,
        "steps": [
            "Drink a glass of water & stretch for 30s",
            "Commit to just 10 minutes (2-minute rule)",
            "Start with 1 easy warm-up problem",
        ],
    },
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS pre_study_ritual_logs (
            log_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            template_id TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 1,
            session_focus_score INTEGER DEFAULT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def log_ritual_completion(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    template_id = str(payload.get("template_id") or "deep_focus").strip().lower()
    if template_id not in RITUAL_TEMPLATES:
        template_id = "deep_focus"
    completed = 1 if payload.get("completed", True) else 0
    fs = payload.get("session_focus_score")
    focus_score = max(1, min(10, int(fs))) if fs is not None and str(fs).strip() != "" else None

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO pre_study_ritual_logs (log_id, user_id, template_id, completed, session_focus_score, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (f"rit-{uuid.uuid4().hex[:10]}", user_id, template_id, completed, focus_score, _utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()

    return get_ritual_stats(user_id)


def get_ritual_stats(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM pre_study_ritual_logs WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    logs = [dict(r) for r in rows]
    total = len(logs)
    done = sum(1 for l in logs if l["completed"])
    adherence = round((done / total) * 100.0, 1) if total else 0.0

    with_ritual = [l["session_focus_score"] for l in logs if l["completed"] and l["session_focus_score"] is not None]
    without_ritual = [l["session_focus_score"] for l in logs if not l["completed"] and l["session_focus_score"] is not None]
    if with_ritual:
        avg_with = round(sum(with_ritual) / len(with_ritual), 1)
        avg_without = round(sum(without_ritual) / len(without_ritual), 1) if without_ritual else "N/A"
        impact = f"Focus score with ritual: {avg_with}/10 vs without: {avg_without}/10."
    else:
        impact = "Log session focus scores (1-10) to measure ritual impact."

    return {
        "total_sessions": total,
        "adherence_pct": adherence,
        "impact_correlation": impact,
        "logs": logs,
    }
