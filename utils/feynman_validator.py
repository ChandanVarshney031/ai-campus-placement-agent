"""
Feynman-Technique Explainer-Validator for Teaching Back.

Provides:
- Plain-language explanation evaluation
- Feedback rubric (Clarity, Completeness, Jargon Control)
- Improvement suggestions
- Explanation-history tracking in SQLite
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

HEAVY_JARGON_TERMS = {
    "polymorphism",
    "idempotent",
    "amortized",
    "orthogonal",
    "isomorphic",
    "asymptotic",
    "deterministic",
    "heuristic",
}


class FeynmanError(Exception):
    """Domain error with HTTP status code for Feynman validator."""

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
        CREATE TABLE IF NOT EXISTS feynman_explanations (
            explanation_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            concept TEXT NOT NULL,
            explanation_text TEXT NOT NULL,
            overall_score INTEGER NOT NULL,
            rubric_json TEXT NOT NULL,
            suggestions_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def evaluate_feynman_explanation(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    concept = str(payload.get("concept") or "").strip()
    text = str(payload.get("explanation_text") or "").strip()
    if not concept or not text:
        raise FeynmanError("concept and explanation_text are required.", 400)

    words = text.split()
    word_count = len(words)
    lower = text.lower()

    # Clarity (0-35)
    clarity = 20
    if 20 <= word_count <= 180:
        clarity += 15
    elif word_count >= 10:
        clarity += 8

    # Completeness (0-35)
    completeness = 15
    if any(k in lower for k in ("example", "for instance", "like ", "imagine", "means")):
        completeness += 12
    if any(k in lower for k in ("because", "so that", "therefore", "which")):
        completeness += 8

    # Jargon Control (0-30)
    used_jargon = [t for t in HEAVY_JARGON_TERMS if t in lower]
    jargon_score = max(10, 30 - (len(used_jargon) * 7))

    rubric = {
        "clarity": min(35, clarity),
        "completeness": min(35, completeness),
        "jargon_control": jargon_score,
    }
    overall_score = sum(rubric.values())

    suggestions: List[str] = []
    if word_count < 20:
        suggestions.append("Expand your explanation slightly so a beginner can follow the full idea.")
    if rubric["completeness"] < 28:
        suggestions.append("Add a concrete everyday analogy or example ('imagine...', 'for example...').")
    if used_jargon:
        suggestions.append(f"Simplify or define jargon terms: {', '.join(used_jargon)}.")
    if not suggestions:
        suggestions.append("Clear, jargon-free explanation with a helpful example!")

    explanation_id = f"fey-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO feynman_explanations (
                explanation_id, user_id, concept, explanation_text,
                overall_score, rubric_json, suggestions_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                explanation_id,
                user_id,
                concept[:120],
                text[:3000],
                overall_score,
                json.dumps(rubric),
                json.dumps(suggestions),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "explanation_id": explanation_id,
        "concept": concept,
        "overall_score": overall_score,
        "rubric": rubric,
        "suggestions": suggestions,
        "created_at": now_iso,
    }


def list_feynman_history(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM feynman_explanations WHERE user_id = ? ORDER BY created_at DESC LIMIT 15",
            (user_id,),
        ).fetchall()
        return [
            {
                "explanation_id": r["explanation_id"],
                "concept": r["concept"],
                "explanation_text": r["explanation_text"],
                "overall_score": r["overall_score"],
                "rubric": json.loads(r["rubric_json"]),
                "suggestions": json.loads(r["suggestions_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()
