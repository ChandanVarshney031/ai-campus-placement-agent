"""
Concept-Explanation Generator with Multi-Level Simplification.

Provides:
- Multi-level explanation generator (eli5, undergrad, deep_dive)
- Analogy integration
- Saved explanations per concept in SQLite
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

LEVELS: List[str] = ["eli5", "undergrad", "deep_dive"]


class ConceptSimplifierError(Exception):
    """Domain error with HTTP status code for concept simplifier."""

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
        CREATE TABLE IF NOT EXISTS saved_concept_explanations (
            explanation_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            concept TEXT NOT NULL,
            level TEXT NOT NULL,
            analogy TEXT NOT NULL,
            explanation TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def generate_multi_level_explanation(user_id: str, concept: str, level: str = "undergrad") -> Dict[str, Any]:
    clean_concept = concept.strip()
    if not clean_concept:
        raise ConceptSimplifierError("concept is required.", 400)
    lvl = level.strip().lower()
    if lvl not in LEVELS:
        lvl = "undergrad"

    analogy = f"Think of {clean_concept} like organizing a busy campus library: clear rules keep lookups fast even as crowds grow."
    if lvl == "eli5":
        explanation = f"{clean_concept} is a simple way to organize work so nothing gets lost or stuck."
    elif lvl == "deep_dive":
        explanation = (
            f"{clean_concept} balances latency, throughput, and consistency trade-offs under concurrent load; "
            "in interviews, discuss failure modes, time/space bounds, and partitioning."
        )
    else:
        explanation = (
            f"{clean_concept} solves a core engineering bottleneck by structuring data or control flow predictably. "
            "Explain its purpose, one concrete example, and its main trade-off."
        )

    explanation_id = f"exp-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO saved_concept_explanations (
                explanation_id, user_id, concept, level, analogy, explanation, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (explanation_id, user_id, clean_concept[:120], lvl, analogy, explanation, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "explanation_id": explanation_id,
        "concept": clean_concept,
        "level": lvl,
        "analogy": analogy,
        "explanation": explanation,
        "created_at": now_iso,
    }


def list_saved_explanations(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM saved_concept_explanations WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
