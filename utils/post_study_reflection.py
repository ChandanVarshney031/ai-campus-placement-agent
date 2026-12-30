"""
Post-Study Reflection Generator for Retention.

Provides:
- Reflection template library (Feynman, Mistake-Log, Active-Recall, Synthesis)
- Auto-generated prompts based on session content
- Reflection logging and next-step integration
- Reflection-history review in SQLite
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

REFLECTION_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "feynman": {
        "name": "Feynman Explain-Back",
        "description": "Explain the core concept in plain language as if teaching a peer.",
    },
    "mistake_log": {
        "name": "Mistake-Log & Edge Cases",
        "description": "Capture what tripped you up and the exact invariant or edge case that fixes it.",
    },
    "active_recall": {
        "name": "Active-Recall Summary",
        "description": "Write 3 key takeaways from memory without looking at notes.",
    },
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS post_study_reflections (
            reflection_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            template_id TEXT NOT NULL,
            session_topic TEXT NOT NULL,
            prompts_json TEXT NOT NULL,
            reflection_text TEXT NOT NULL,
            next_step TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def generate_prompts_for_session(session_topic: str, template_id: str = "feynman") -> List[str]:
    topic = session_topic.strip() or "today's topic"
    if template_id == "mistake_log":
        return [
            f"What was the trickiest edge case or bug you encountered in {topic}?",
            f"What rule or invariant will prevent that mistake next time?",
        ]
    if template_id == "active_recall":
        return [
            f"Without looking at your notes, what are the 3 core ideas of {topic}?",
            f"What is the time/space or trade-off of {topic}?",
        ]
    return [
        f"Explain {topic} in 3 simple sentences without jargon.",
        f"Give one concrete real-world or interview example of {topic}.",
    ]


def save_reflection(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    template_id = str(payload.get("template_id") or "feynman").strip().lower()
    if template_id not in REFLECTION_TEMPLATES:
        template_id = "feynman"
    topic = str(payload.get("session_topic") or "General Prep").strip()[:120]
    reflection_text = str(payload.get("reflection_text") or "").strip()[:2000]
    prompts = generate_prompts_for_session(topic, template_id)
    next_step = str(payload.get("next_step") or f"Schedule a 15-min spaced-repetition recall on {topic} in 48 hours.").strip()[:300]

    reflection_id = f"ref-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO post_study_reflections (
                reflection_id, user_id, template_id, session_topic,
                prompts_json, reflection_text, next_step, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (reflection_id, user_id, template_id, topic, json.dumps(prompts), reflection_text, next_step, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "reflection_id": reflection_id,
        "template_id": template_id,
        "session_topic": topic,
        "prompts": prompts,
        "next_step": next_step,
        "created_at": now_iso,
    }


def list_reflections(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM post_study_reflections WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        return [
            {
                "reflection_id": r["reflection_id"],
                "template_id": r["template_id"],
                "session_topic": r["session_topic"],
                "prompts": json.loads(r["prompts_json"]),
                "reflection_text": r["reflection_text"],
                "next_step": r["next_step"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()
