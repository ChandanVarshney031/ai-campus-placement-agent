"""
Elevator-Pitch Trainer with AI Feedback.

Provides:
- Script builder from student profile data
- AI feedback rubric (Hook, Relevance, Close)
- Iteration history with score trend
- Shareable best-take link
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection


class ElevatorPitchError(Exception):
    """Domain error with HTTP status code for elevator-pitch trainer."""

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
        CREATE TABLE IF NOT EXISTS elevator_pitch_takes (
            take_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            share_token TEXT NOT NULL UNIQUE,
            target_role TEXT NOT NULL DEFAULT 'Software Engineer',
            script_text TEXT NOT NULL,
            duration_seconds INTEGER NOT NULL DEFAULT 45,
            overall_score INTEGER NOT NULL,
            rubric_json TEXT NOT NULL,
            feedback_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def build_pitch_script(profile: Dict[str, Any]) -> str:
    name = str(profile.get("name") or "Alex").strip()
    role = str(profile.get("target_role") or "Software Engineer").strip()
    skills = str(profile.get("skills") or "Python, SQL, and system design").strip()
    project = str(profile.get("key_project") or "an AI campus placement assistant").strip()
    company = str(profile.get("target_company") or "your engineering team").strip()

    return (
        f"Hi, I'm {name}, a final-year student passionate about building reliable software as a {role}. "
        f"Recently, I built {project} using {skills}, which sharpened my problem-solving and end-to-end delivery skills. "
        f"I'm excited to bring this ownership and technical depth to {company}—could we discuss how my background fits your current team?"
    )


def evaluate_pitch_take(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    script_text = str(payload.get("script_text") or "").strip()
    if not script_text:
        raise ElevatorPitchError("script_text is required.", 400)

    target_role = str(payload.get("target_role") or "Software Engineer").strip()
    try:
        duration_seconds = max(5, min(300, int(payload.get("duration_seconds", 45))))
    except (TypeError, ValueError):
        duration_seconds = 45

    words = script_text.split()
    word_count = len(words)
    lower = script_text.lower()

    # Rubric: Hook (0-35), Relevance (0-35), Close (0-30) -> Total 0-100
    hook = 18
    if any(k in lower for k in ("hi", "hello", "i'm", "i am", "passionate", "built")):
        hook += 12
    if word_count >= 15:
        hook += 5

    relevance = 15
    if target_role.lower() in lower or any(k in lower for k in ("built", "project", "python", "sql", "engineer", "impact")):
        relevance += 15
    if 30 <= duration_seconds <= 75:
        relevance += 5

    close = 12
    if "?" in script_text or any(k in lower for k in ("discuss", "excited", "opportunity", "team", "connect")):
        close += 18

    rubric = {
        "hook": min(35, hook),
        "relevance": min(35, relevance),
        "close": min(30, close),
    }
    overall_score = sum(rubric.values())

    feedback: List[str] = []
    if rubric["hook"] < 28:
        feedback.append("Strengthen your opening hook with a clear role identity and standout achievement.")
    if rubric["relevance"] < 28:
        feedback.append("Tie your key project and technical skills directly to the target role.")
    if rubric["close"] < 24:
        feedback.append("End with a confident call-to-action or question to invite conversation.")
    if duration_seconds > 75:
        feedback.append("Trim your pitch to 30-60 seconds for crisp delivery.")
    if not feedback:
        feedback.append("Great pacing, clear hook, strong relevance, and confident close!")

    take_id = f"pitch-{uuid.uuid4().hex[:10]}"
    share_token = uuid.uuid4().hex[:12]
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO elevator_pitch_takes (
                take_id, user_id, share_token, target_role, script_text,
                duration_seconds, overall_score, rubric_json, feedback_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                take_id,
                user_id,
                share_token,
                target_role,
                script_text[:2000],
                duration_seconds,
                overall_score,
                json.dumps(rubric),
                json.dumps(feedback),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "take_id": take_id,
        "share_token": share_token,
        "overall_score": overall_score,
        "rubric": rubric,
        "feedback": feedback,
        "duration_seconds": duration_seconds,
        "created_at": now_iso,
    }


def get_pitch_history(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM elevator_pitch_takes WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    takes = [
        {
            "take_id": r["take_id"],
            "share_token": r["share_token"],
            "target_role": r["target_role"],
            "script_text": r["script_text"],
            "duration_seconds": r["duration_seconds"],
            "overall_score": r["overall_score"],
            "rubric": json.loads(r["rubric_json"]),
            "feedback": json.loads(r["feedback_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    best_take = max(takes, key=lambda t: t["overall_score"], default=None)
    trend = [t["overall_score"] for t in reversed(takes)]
    return {"takes": takes, "best_take": best_take, "score_trend": trend}


def get_shared_take(share_token: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        r = conn.execute(
            "SELECT * FROM elevator_pitch_takes WHERE share_token = ?",
            (share_token,),
        ).fetchone()
        if not r:
            raise ElevatorPitchError("Shared pitch take not found.", 404)
        return {
            "take_id": r["take_id"],
            "target_role": r["target_role"],
            "script_text": r["script_text"],
            "duration_seconds": r["duration_seconds"],
            "overall_score": r["overall_score"],
            "rubric": json.loads(r["rubric_json"]),
            "created_at": r["created_at"],
        }
    finally:
        conn.close()
