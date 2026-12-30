"""
Learning-Skill Assessment with Meta-Learning Recommendations.

Provides:
- Assessment questionnaire across meta-learning dimensions
- Preference-scoring engine
- Recommendation generator per learning style
- Saved profile and style-change tracking in SQLite
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

META_QUESTIONS: List[Dict[str, Any]] = [
    {
        "id": "ml-1",
        "dimension": "active_recall",
        "prompt": "How often do you test yourself from memory instead of re-reading notes?",
    },
    {
        "id": "ml-2",
        "dimension": "spaced_repetition",
        "prompt": "How consistently do you revisit tough problems days or weeks later?",
    },
    {
        "id": "ml-3",
        "dimension": "interleaving",
        "prompt": "How often do you mix different problem patterns (e.g., Graphs + DP) in one session?",
    },
    {
        "id": "ml-4",
        "dimension": "feynman_synthesis",
        "prompt": "How often do you explain a concept in plain language after studying it?",
    },
]

STYLE_RECOMMENDATIONS: Dict[str, str] = {
    "active_recall": "Adopt closed-book recall: write solutions or key invariants from memory before checking hints.",
    "spaced_repetition": "Use the DSA Pattern Mastery SRS queue to revisit solved problems at 1d, 3d, and 7d intervals.",
    "interleaving": "Mix 2 different topics per study block (e.g., 30m SQL + 30m Graphs) to sharpen pattern selection.",
    "feynman_synthesis": "Use the Post-Study Reflection Generator to summarize each topic in 3 plain-language sentences.",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta_learning_assessments (
            assessment_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            scores_json TEXT NOT NULL,
            dominant_skill TEXT NOT NULL,
            focus_skill TEXT NOT NULL,
            recommendations_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def submit_meta_assessment(user_id: str, answers: Dict[str, int]) -> Dict[str, Any]:
    scores: Dict[str, int] = {}
    for q in META_QUESTIONS:
        dim = q["dimension"]
        try:
            val = max(1, min(5, int(answers.get(q["id"], 3))))
        except (TypeError, ValueError):
            val = 3
        scores[dim] = val * 20  # 20..100 scale

    dominant = max(scores, key=lambda k: scores[k])
    focus = min(scores, key=lambda k: scores[k])
    recommendations = [
        STYLE_RECOMMENDATIONS[focus],
        f"Leverage your strength in {dominant.replace('_', ' ').title()} to anchor weekly reviews.",
    ]

    assessment_id = f"ml-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO meta_learning_assessments (
                assessment_id, user_id, scores_json, dominant_skill,
                focus_skill, recommendations_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assessment_id,
                user_id,
                json.dumps(scores),
                dominant,
                focus,
                json.dumps(recommendations),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return get_meta_learning_profile(user_id)


def get_meta_learning_profile(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM meta_learning_assessments WHERE user_id = ? ORDER BY created_at DESC LIMIT 10",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {
            "has_profile": False,
            "latest": None,
            "history": [],
        }

    history = [
        {
            "assessment_id": r["assessment_id"],
            "scores": json.loads(r["scores_json"]),
            "dominant_skill": r["dominant_skill"],
            "focus_skill": r["focus_skill"],
            "recommendations": json.loads(r["recommendations_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return {
        "has_profile": True,
        "latest": history[0],
        "history": history,
    }
