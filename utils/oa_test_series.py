"""
OA Test-Series Catalog with Real Exam Patterns.

Provides:
- JSON-configured test-series definitions (data/oa_test_series.json)
- Full-length timed mock attempt tracking
- Percentile estimation vs cohort
- Section-wise weak-area reports
- Company-specific series filtering
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

CATALOG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "oa_test_series.json",
)


class OATestSeriesError(Exception):
    """Domain error with HTTP status code for OA test-series."""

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
        CREATE TABLE IF NOT EXISTS oa_mock_attempts (
            attempt_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            series_id TEXT NOT NULL,
            company TEXT NOT NULL,
            total_score REAL NOT NULL,
            percentile REAL NOT NULL,
            section_scores_json TEXT NOT NULL,
            weak_areas_json TEXT NOT NULL,
            time_taken_minutes INTEGER NOT NULL DEFAULT 60,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def load_test_series_catalog(company: Optional[str] = None) -> List[Dict[str, Any]]:
    with open(CATALOG_PATH, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    series = data.get("series", [])
    if company:
        target = company.strip().lower()
        series = [s for s in series if s.get("company", "").lower() == target]
    return series


def get_test_series(series_id: str) -> Dict[str, Any]:
    for s in load_test_series_catalog():
        if s["series_id"] == series_id:
            return s
    raise OATestSeriesError("Test series not found.", 404)


def submit_mock_attempt(user_id: str, series_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    series = get_test_series(series_id)
    section_scores = payload.get("section_scores")
    if not isinstance(section_scores, dict) or not section_scores:
        raise OATestSeriesError("section_scores object is required.", 400)

    normalized_scores: Dict[str, float] = {}
    weak_areas: List[Dict[str, Any]] = []
    for sec in series["sections"]:
        sid = sec["id"]
        try:
            val = max(0.0, min(100.0, float(section_scores.get(sid, 0.0))))
        except (TypeError, ValueError):
            val = 0.0
        normalized_scores[sid] = round(val, 1)
        if val < 60.0:
            weak_areas.append(
                {
                    "section_id": sid,
                    "section_name": sec["name"],
                    "score": round(val, 1),
                    "recommendation": f"Focus on {sec['name']} drills to push above 60%.",
                }
            )

    total_score = round(sum(normalized_scores.values()) / max(1, len(normalized_scores)), 1)
    try:
        time_taken = max(1, int(payload.get("time_taken_minutes", series["duration_minutes"])))
    except (TypeError, ValueError):
        time_taken = series["duration_minutes"]

    conn = _get_conn()
    try:
        cohort_rows = conn.execute(
            "SELECT total_score FROM oa_mock_attempts WHERE series_id = ?",
            (series_id,),
        ).fetchall()
        if cohort_rows:
            below = sum(1 for r in cohort_rows if float(r["total_score"]) <= total_score)
            percentile = round((below / len(cohort_rows)) * 100.0, 1)
        else:
            percentile = round(min(99.0, max(10.0, total_score * 0.95)), 1)

        attempt_id = f"oa-{uuid.uuid4().hex[:10]}"
        now_iso = _utc_now_iso()
        conn.execute(
            """
            INSERT INTO oa_mock_attempts (
                attempt_id, user_id, series_id, company, total_score, percentile,
                section_scores_json, weak_areas_json, time_taken_minutes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                user_id,
                series_id,
                series["company"],
                total_score,
                percentile,
                json.dumps(normalized_scores),
                json.dumps(weak_areas),
                time_taken,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "attempt_id": attempt_id,
        "series_id": series_id,
        "company": series["company"],
        "total_score": total_score,
        "percentile": percentile,
        "section_scores": normalized_scores,
        "weak_areas": weak_areas,
        "time_taken_minutes": time_taken,
        "created_at": now_iso,
    }


def list_user_attempts(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM oa_mock_attempts WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "attempt_id": r["attempt_id"],
                "series_id": r["series_id"],
                "company": r["company"],
                "total_score": r["total_score"],
                "percentile": r["percentile"],
                "section_scores": json.loads(r["section_scores_json"]),
                "weak_areas": json.loads(r["weak_areas_json"]),
                "time_taken_minutes": r["time_taken_minutes"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()
