"""
Session-Quality Self-Rating with AI Suggestions.

Provides:
- Session metrics collection (focus, retention, pacing, energy, duration)
- AI suggestion engine targeting the weakest session dimension
- Rating-history analytics in SQLite
"""

from __future__ import annotations

import json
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
        CREATE TABLE IF NOT EXISTS session_quality_ratings (
            rating_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            topic TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            focus_rating INTEGER NOT NULL,
            retention_rating INTEGER NOT NULL,
            pacing_rating INTEGER NOT NULL,
            overall_rating REAL NOT NULL,
            suggestions_json TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _generate_ai_suggestions(focus: int, retention: int, pacing: int, duration: int) -> List[str]:
    suggestions: List[str] = []
    if focus <= 2:
        suggestions.append("Focus was low: use a 25-minute Pomodoro block and enable DND mode.")
    if retention <= 2:
        suggestions.append("Retention was low: end the session with a 5-minute Feynman explain-back.")
    if pacing <= 2:
        suggestions.append("Pacing felt off: break the topic into smaller 20-minute sub-goals.")
    if duration > 120 and focus <= 3:
        suggestions.append("Long session (>2h) reduced focus: cap deep-work blocks at 75 minutes.")
    if not suggestions:
        suggestions.append("Strong session quality! Keep this cadence and schedule a 48h spaced review.")
    return suggestions


def submit_session_rating(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    topic = str(payload.get("topic") or "General Study").strip()[:120]
    duration = max(10, min(300, int(payload.get("duration_minutes", 60))))
    focus = max(1, min(5, int(payload.get("focus_rating", 4))))
    retention = max(1, min(5, int(payload.get("retention_rating", 4))))
    pacing = max(1, min(5, int(payload.get("pacing_rating", 4))))
    notes = str(payload.get("notes") or "").strip()[:500]

    overall = round((focus + retention + pacing) / 3.0, 2)
    suggestions = _generate_ai_suggestions(focus, retention, pacing, duration)
    rating_id = f"sqr-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO session_quality_ratings (
                rating_id, user_id, topic, duration_minutes, focus_rating,
                retention_rating, pacing_rating, overall_rating, suggestions_json, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rating_id, user_id, topic, duration, focus, retention, pacing, overall, json.dumps(suggestions), notes, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_rating_dashboard(user_id)


def get_rating_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM session_quality_ratings WHERE user_id = ? ORDER BY created_at DESC LIMIT 15",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    ratings = [
        {
            "rating_id": r["rating_id"],
            "topic": r["topic"],
            "duration_minutes": r["duration_minutes"],
            "focus_rating": r["focus_rating"],
            "retention_rating": r["retention_rating"],
            "pacing_rating": r["pacing_rating"],
            "overall_rating": r["overall_rating"],
            "suggestions": json.loads(r["suggestions_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]

    avg_overall = round(sum(r["overall_rating"] for r in ratings) / len(ratings), 2) if ratings else 0.0
    return {"avg_overall": avg_overall, "ratings": ratings}
