"""
TPO-Facing Analytics Dashboard for Placement Cells.

Privacy Model:
1. Opt-In Participation: Only students who explicitly opt in are included in
   institutional cohort aggregates.
2. k-Anonymity Floor (k = 5): Any cohort/branch/track slice with fewer than
   K_ANONYMITY_FLOOR opted-in students has its metrics suppressed to prevent
   re-identification.
3. No Individual PII: Exports and dashboard responses contain only aggregated
   cohort counts, readiness averages, and placement rates.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

K_ANONYMITY_FLOOR: int = 5


class TPOAnalyticsError(Exception):
    """Domain error with HTTP status code for TPO analytics."""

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
        CREATE TABLE IF NOT EXISTS tpo_student_opt_in (
            user_id TEXT PRIMARY KEY,
            branch TEXT NOT NULL DEFAULT 'CSE',
            graduation_year INTEGER NOT NULL DEFAULT 2027,
            readiness_score REAL NOT NULL DEFAULT 75.0,
            placed INTEGER NOT NULL DEFAULT 0,
            opted_in INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def set_student_opt_in(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    opted_in = 1 if payload.get("opted_in", True) else 0
    branch = str(payload.get("branch") or "CSE").strip().upper()[:20]
    try:
        graduation_year = int(payload.get("graduation_year", 2027))
    except (TypeError, ValueError):
        graduation_year = 2027
    try:
        readiness_score = max(0.0, min(100.0, float(payload.get("readiness_score", 75.0))))
    except (TypeError, ValueError):
        readiness_score = 75.0
    placed = 1 if payload.get("placed", False) else 0
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO tpo_student_opt_in (
                user_id, branch, graduation_year, readiness_score, placed, opted_in, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                branch = excluded.branch,
                graduation_year = excluded.graduation_year,
                readiness_score = excluded.readiness_score,
                placed = excluded.placed,
                opted_in = excluded.opted_in,
                updated_at = excluded.updated_at
            """,
            (user_id, branch, graduation_year, readiness_score, placed, opted_in, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "user_id": user_id,
        "branch": branch,
        "graduation_year": graduation_year,
        "opted_in": bool(opted_in),
    }


def get_student_opt_in(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM tpo_student_opt_in WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            return {"user_id": user_id, "opted_in": False, "branch": "CSE", "graduation_year": 2027}
        return {
            "user_id": row["user_id"],
            "opted_in": bool(row["opted_in"]),
            "branch": row["branch"],
            "graduation_year": row["graduation_year"],
        }
    finally:
        conn.close()


def get_institution_analytics(k_floor: int = K_ANONYMITY_FLOOR) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT branch, graduation_year,
                   COUNT(*) AS student_count,
                   AVG(readiness_score) AS avg_readiness,
                   SUM(placed) AS placed_count
            FROM tpo_student_opt_in
            WHERE opted_in = 1
            GROUP BY branch, graduation_year
            ORDER BY graduation_year DESC, branch ASC
            """
        ).fetchall()
    finally:
        conn.close()

    cohorts: List[Dict[str, Any]] = []
    total_opted_in = 0
    suppressed_cohorts = 0

    for r in rows:
        count = int(r["student_count"])
        total_opted_in += count
        if count < k_floor:
            suppressed_cohorts += 1
            cohorts.append(
                {
                    "branch": r["branch"],
                    "graduation_year": r["graduation_year"],
                    "student_count": f"< {k_floor} (suppressed)",
                    "avg_readiness": "Suppressed (k-anonymity)",
                    "placement_rate": "Suppressed (k-anonymity)",
                    "suppressed": True,
                }
            )
        else:
            placed = int(r["placed_count"] or 0)
            cohorts.append(
                {
                    "branch": r["branch"],
                    "graduation_year": r["graduation_year"],
                    "student_count": count,
                    "avg_readiness": round(float(r["avg_readiness"] or 0.0), 1),
                    "placement_rate": round((placed / count) * 100.0, 1),
                    "suppressed": False,
                }
            )

    return {
        "k_anonymity_floor": k_floor,
        "total_opted_in": total_opted_in,
        "suppressed_cohorts": suppressed_cohorts,
        "cohorts": cohorts,
        "privacy_model": {
            "opt_in_only": True,
            "k_anonymity_floor": k_floor,
            "pii_excluded": True,
            "description": f"Only opted-in students are aggregated. Cohorts with fewer than {k_floor} students are suppressed.",
        },
    }


def export_analytics_csv(k_floor: int = K_ANONYMITY_FLOOR) -> str:
    data = get_institution_analytics(k_floor=k_floor)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Branch", "Graduation Year", "Opted-In Students", "Avg Readiness", "Placement Rate (%)", "Suppressed"])
    for c in data["cohorts"]:
        writer.writerow([
            c["branch"],
            c["graduation_year"],
            c["student_count"],
            c["avg_readiness"],
            c["placement_rate"],
            c["suppressed"],
        ])
    return output.getvalue()
