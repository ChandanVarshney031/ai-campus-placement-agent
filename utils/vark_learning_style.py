"""
VARK Learning-Style Quiz with Content Recommendations.

Provides:
- VARK assessment (Visual, Auditory, Read/Write, Kinesthetic)
- Preference profile & dominant modality
- Content-format adaptation hooks for placement prep
- Reassessment cadence scheduling
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

VARK_QUESTIONS: List[Dict[str, Any]] = [
    {
        "id": "q1",
        "prompt": "When learning a new DSA algorithm, you prefer:",
        "options": {
            "V": "Flowcharts, dry-run diagrams, and visual animations",
            "A": "Listening to a walkthrough or explaining it out loud",
            "R": "Reading written notes, pseudocode, and documentation",
            "K": "Coding it immediately and debugging test cases",
        },
    },
    {
        "id": "q2",
        "prompt": "When preparing for System Design interviews, you retain best by:",
        "options": {
            "V": "Drawing architecture boxes and data-flow arrows",
            "A": "Discussing trade-offs in a mock interview or study group",
            "R": "Writing structured design docs and checklists",
            "K": "Building a small prototype or load-test script",
        },
    },
    {
        "id": "q3",
        "prompt": "When reviewing Core CS (OS/DBMS/CN), you prefer:",
        "options": {
            "V": "Mind maps and memory-layout diagrams",
            "A": "Teaching the concept to a prep partner",
            "R": "Summarizing key definitions into flashcards",
            "K": "Solving hands-on SQL queries and OS lab exercises",
        },
    },
    {
        "id": "q4",
        "prompt": "Before a campus placement drive, you feel most confident after:",
        "options": {
            "V": "Scanning visual cheat-sheets",
            "A": "Rehearsing your elevator pitch out loud",
            "R": "Reviewing your written STAR stories",
            "K": "Completing a full-length timed OA mock",
        },
    },
]

CONTENT_ADAPTATION_HOOKS: Dict[str, Dict[str, Any]] = {
    "V": {
        "modality": "Visual",
        "recommended_tools": [
            {"label": "System-Design Whiteboard", "url": "/system-design-whiteboard"},
            {"label": "DSA Pattern Mastery Diagrams", "url": "/dsa-pattern-mastery"},
        ],
        "format_hint": "Prefer architecture diagrams, dry-run tables, and visual mind maps.",
    },
    "A": {
        "modality": "Auditory",
        "recommended_tools": [
            {"label": "Elevator-Pitch Trainer", "url": "/elevator-pitch-trainer"},
            {"label": "Group-Study Prep Partners", "url": "/group-study"},
        ],
        "format_hint": "Use think-aloud narration, peer mock interviews, and verbal recaps.",
    },
    "R": {
        "modality": "Read/Write",
        "recommended_tools": [
            {"label": "Pre-Study Rituals & Debriefs", "url": "/study-rituals"},
            {"label": "Weekly Review Generator", "url": "/weekly-review"},
        ],
        "format_hint": "Use structured checklists, written STAR notes, and concise summaries.",
    },
    "K": {
        "modality": "Kinesthetic",
        "recommended_tools": [
            {"label": "OA Test-Series Catalog", "url": "/oa-test-series"},
            {"label": "DSA Pattern Mastery Path", "url": "/dsa-pattern-mastery"},
        ],
        "format_hint": "Prioritize timed coding mocks, hands-on debugging, and active drills.",
    },
}


class VARKError(Exception):
    """Domain error with HTTP status code for VARK quiz."""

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
        CREATE TABLE IF NOT EXISTS vark_profiles (
            user_id TEXT PRIMARY KEY,
            scores_json TEXT NOT NULL,
            dominant_modality TEXT NOT NULL,
            cadence_days INTEGER NOT NULL DEFAULT 90,
            next_reassessment_date TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def submit_vark_assessment(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    answers = payload.get("answers")
    if not isinstance(answers, dict) or not answers:
        raise VARKError("answers object is required.", 400)

    scores: Dict[str, int] = {"V": 0, "A": 0, "R": 0, "K": 0}
    for val in answers.values():
        key = str(val or "").strip().upper()
        if key in scores:
            scores[key] += 1

    dominant = max(scores, key=lambda k: scores[k])
    try:
        cadence_days = max(14, min(365, int(payload.get("cadence_days", 90))))
    except (TypeError, ValueError):
        cadence_days = 90

    now = _utc_now()
    next_date = (now + timedelta(days=cadence_days)).date().isoformat()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO vark_profiles (
                user_id, scores_json, dominant_modality, cadence_days,
                next_reassessment_date, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                scores_json = excluded.scores_json,
                dominant_modality = excluded.dominant_modality,
                cadence_days = excluded.cadence_days,
                next_reassessment_date = excluded.next_reassessment_date,
                updated_at = excluded.updated_at
            """,
            (user_id, json.dumps(scores), dominant, cadence_days, next_date, now.isoformat()),
        )
        conn.commit()
    finally:
        conn.close()

    return get_vark_profile(user_id)


def get_vark_profile(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM vark_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            return {
                "has_profile": False,
                "dominant_modality": "K",
                "scores": {"V": 0, "A": 0, "R": 0, "K": 0},
                "adaptation": CONTENT_ADAPTATION_HOOKS["K"],
                "cadence_days": 90,
                "next_reassessment_date": None,
            }
        dom = row["dominant_modality"]
        return {
            "has_profile": True,
            "dominant_modality": dom,
            "scores": json.loads(row["scores_json"]),
            "adaptation": CONTENT_ADAPTATION_HOOKS.get(dom, CONTENT_ADAPTATION_HOOKS["K"]),
            "cadence_days": row["cadence_days"],
            "next_reassessment_date": row["next_reassessment_date"],
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()
