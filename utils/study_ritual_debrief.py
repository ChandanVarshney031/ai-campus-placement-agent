"""
Pre-Study Ritual and Post-Study Debrief Templates.

Provides:
- Default & customizable pre-study ritual prompts
- Post-study debrief capture (what clicked, blockers, energy level)
- Next-session suggestions derived from debriefs
- Consistency stats (completed rituals, debriefs, completion rate)
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

DEFAULT_PRE_STUDY_RITUAL: List[str] = [
    "Silence phone notifications & close unrelated tabs",
    "Set a single measurable goal for this study block",
    "Keep water and rough scratchpad ready",
]


class StudyRitualError(Exception):
    """Domain error with HTTP status code for study ritual & debrief."""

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
        CREATE TABLE IF NOT EXISTS study_ritual_config (
            user_id TEXT PRIMARY KEY,
            prompts_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS study_session_debriefs (
            debrief_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            session_topic TEXT NOT NULL,
            ritual_completed INTEGER NOT NULL DEFAULT 1,
            what_clicked TEXT NOT NULL DEFAULT '',
            blocker TEXT NOT NULL DEFAULT '',
            energy_level INTEGER NOT NULL DEFAULT 3,
            next_suggestion TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def get_ritual_prompts(user_id: str) -> List[str]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT prompts_json FROM study_ritual_config WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row:
            return json.loads(row["prompts_json"])
        return list(DEFAULT_PRE_STUDY_RITUAL)
    finally:
        conn.close()


def save_ritual_prompts(user_id: str, prompts: List[str]) -> List[str]:
    cleaned = [str(p).strip() for p in prompts if str(p).strip()]
    if not cleaned:
        raise StudyRitualError("At least one ritual prompt is required.", 400)
    now_iso = _utc_now_iso()
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO study_ritual_config (user_id, prompts_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                prompts_json = excluded.prompts_json,
                updated_at = excluded.updated_at
            """,
            (user_id, json.dumps(cleaned), now_iso),
        )
        conn.commit()
    finally:
        conn.close()
    return cleaned


def submit_debrief(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    topic = str(payload.get("session_topic") or "DSA Practice").strip()
    ritual_completed = 1 if payload.get("ritual_completed", True) else 0
    what_clicked = str(payload.get("what_clicked") or "").strip()[:500]
    blocker = str(payload.get("blocker") or "").strip()[:500]
    try:
        energy = max(1, min(5, int(payload.get("energy_level", 3))))
    except (TypeError, ValueError):
        energy = 3

    if blocker:
        next_suggestion = f"Start next session with a 15-min targeted drill on: {blocker}."
    elif energy <= 2:
        next_suggestion = "Schedule a lighter review block next (flashcards or easy problems) to recover energy."
    else:
        next_suggestion = f"Momentum is high on {topic}! Advance to a timed medium/hard problem next."

    debrief_id = f"deb-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO study_session_debriefs (
                debrief_id, user_id, session_topic, ritual_completed,
                what_clicked, blocker, energy_level, next_suggestion, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                debrief_id,
                user_id,
                topic,
                ritual_completed,
                what_clicked,
                blocker,
                energy,
                next_suggestion,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "debrief_id": debrief_id,
        "session_topic": topic,
        "ritual_completed": bool(ritual_completed),
        "next_suggestion": next_suggestion,
        "created_at": now_iso,
    }


def get_ritual_dashboard(user_id: str) -> Dict[str, Any]:
    prompts = get_ritual_prompts(user_id)
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM study_session_debriefs WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    debriefs = [
        {
            "debrief_id": r["debrief_id"],
            "session_topic": r["session_topic"],
            "ritual_completed": bool(r["ritual_completed"]),
            "what_clicked": r["what_clicked"],
            "blocker": r["blocker"],
            "energy_level": r["energy_level"],
            "next_suggestion": r["next_suggestion"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    total = len(debriefs)
    ritual_done = sum(1 for d in debriefs if d["ritual_completed"])
    consistency_pct = round((ritual_done / total) * 100.0, 1) if total else 0.0

    return {
        "prompts": prompts,
        "debriefs": debriefs,
        "stats": {
            "total_sessions": total,
            "rituals_completed": ritual_done,
            "consistency_pct": consistency_pct,
        },
    }
