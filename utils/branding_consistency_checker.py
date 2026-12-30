"""
Personal-Branding Consistency Checker across Resume, LinkedIn, GitHub, and Portfolio.

Extends individual auditors (such as the Digital Footprint Audit) by focusing
specifically on cross-platform consistency:
- Multi-source audit (manual entry + optional integration metadata)
- Consistency scorecard (0-100 across identity, skills, timeline, and links)
- Prioritized fix list with completion tracking
- Re-check cadence scheduling
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from db.connection import open_sqlite_connection

SOURCES: List[str] = ["resume", "linkedin", "github", "portfolio"]

PRIORITY_ORDER: Dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


class BrandingConsistencyError(Exception):
    """Domain error with HTTP status code for branding consistency operations."""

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
        CREATE TABLE IF NOT EXISTS branding_consistency_audits (
            audit_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            sources_json TEXT NOT NULL,
            overall_score INTEGER NOT NULL,
            grade TEXT NOT NULL,
            dimension_scores_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS branding_consistency_fixes (
            fix_id TEXT PRIMARY KEY,
            audit_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            dimension TEXT NOT NULL,
            priority TEXT NOT NULL,
            title TEXT NOT NULL,
            recommendation TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS branding_recheck_cadence (
            user_id TEXT PRIMARY KEY,
            cadence_days INTEGER NOT NULL DEFAULT 60,
            next_check_date TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _normalize_skills(raw: Any) -> Set[str]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        items = raw.split(",")
    else:
        items = []
    return {str(x).strip().lower() for x in items if str(x).strip()}


def _score_to_grade(score: int) -> str:
    if score >= 85:
        return "A"
    if score >= 70:
        return "B"
    if score >= 50:
        return "C"
    return "D"


def run_consistency_audit(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates consistency across resume, linkedin, github, and portfolio inputs.
    """
    sources_input = payload.get("sources")
    if not isinstance(sources_input, dict) or not sources_input:
        raise BrandingConsistencyError("sources object with at least two platforms is required.", 400)

    normalized_sources: Dict[str, Dict[str, Any]] = {}
    for src in SOURCES:
        raw_src = sources_input.get(src) or {}
        if not isinstance(raw_src, dict):
            raw_src = {}
        normalized_sources[src] = {
            "headline": str(raw_src.get("headline") or "").strip(),
            "target_role": str(raw_src.get("target_role") or "").strip().lower(),
            "skills": sorted(_normalize_skills(raw_src.get("skills"))),
            "experience_summary": str(raw_src.get("experience_summary") or "").strip(),
            "profile_url": str(raw_src.get("profile_url") or "").strip(),
        }

    active_sources = [s for s, v in normalized_sources.items() if any(v.values())]
    if len(active_sources) < 2:
        raise BrandingConsistencyError("Provide data for at least two platforms to check consistency.", 400)

    fixes: List[Dict[str, Any]] = []

    # 1. Identity & Target Role Alignment (25 pts)
    roles = {normalized_sources[s]["target_role"] for s in active_sources if normalized_sources[s]["target_role"]}
    if len(roles) == 1:
        identity_score = 25
    elif len(roles) > 1:
        identity_score = 12
        fixes.append(
            {
                "dimension": "identity",
                "priority": "high",
                "title": "Align target role/headline across platforms",
                "recommendation": f"Found differing target roles ({', '.join(sorted(roles))}). Standardize your headline across {', '.join(active_sources)}.",
            }
        )
    else:
        identity_score = 10
        fixes.append(
            {
                "dimension": "identity",
                "priority": "medium",
                "title": "Add explicit target role to profiles",
                "recommendation": "Include a clear target role in your resume, LinkedIn, and portfolio headers.",
            }
        )

    # 2. Skills & Tech Stack Parity (30 pts)
    resume_skills = set(normalized_sources["resume"]["skills"])
    other_skills: Set[str] = set()
    for s in active_sources:
        if s != "resume":
            other_skills |= set(normalized_sources[s]["skills"])

    if resume_skills and other_skills:
        overlap = len(resume_skills & other_skills)
        union = len(resume_skills | other_skills)
        ratio = overlap / union if union else 1.0
        skills_score = round(30 * ratio)
        missing_on_others = sorted(resume_skills - other_skills)
        if missing_on_others:
            fixes.append(
                {
                    "dimension": "skills",
                    "priority": "high",
                    "title": "Sync core resume skills to LinkedIn/GitHub",
                    "recommendation": f"Skills on resume missing elsewhere: {', '.join(missing_on_others[:6])}.",
                }
            )
    else:
        skills_score = 15
        fixes.append(
            {
                "dimension": "skills",
                "priority": "medium",
                "title": "Populate skills across all active profiles",
                "recommendation": "List your top technical skills consistently on Resume, LinkedIn, and GitHub.",
            }
        )

    # 3. Experience & Project Narrative Consistency (25 pts)
    narratives = [normalized_sources[s]["experience_summary"] for s in active_sources if normalized_sources[s]["experience_summary"]]
    if len(narratives) >= 2:
        narrative_score = 25
    else:
        narrative_score = 12
        fixes.append(
            {
                "dimension": "narrative",
                "priority": "medium",
                "title": "Align project & experience descriptions",
                "recommendation": "Ensure your key project titles and dates match between your Resume, LinkedIn, and Portfolio.",
            }
        )

    # 4. Cross-Platform Links & Reachability (20 pts)
    urls_present = sum(1 for s in ("linkedin", "github", "portfolio") if normalized_sources[s]["profile_url"])
    links_score = min(20, urls_present * 7)
    if urls_present < 2:
        fixes.append(
            {
                "dimension": "links",
                "priority": "low",
                "title": "Add cross-links between profiles",
                "recommendation": "Link your GitHub, LinkedIn, and Portfolio URLs in your resume header and profile bios.",
            }
        )

    overall_score = min(100, identity_score + skills_score + narrative_score + links_score)
    grade = _score_to_grade(overall_score)
    dimension_scores = {
        "identity": identity_score,
        "skills": skills_score,
        "narrative": narrative_score,
        "links": links_score,
    }

    fixes.sort(key=lambda x: PRIORITY_ORDER.get(x["priority"], 3))
    audit_id = f"brand-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now().isoformat()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO branding_consistency_audits (
                audit_id, user_id, sources_json, overall_score, grade,
                dimension_scores_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                user_id,
                json.dumps(normalized_sources),
                overall_score,
                grade,
                json.dumps(dimension_scores),
                now_iso,
            ),
        )
        for fix in fixes:
            conn.execute(
                """
                INSERT INTO branding_consistency_fixes (
                    fix_id, audit_id, user_id, dimension, priority, title,
                    recommendation, completed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    f"bfix-{uuid.uuid4().hex[:10]}",
                    audit_id,
                    user_id,
                    fix["dimension"],
                    fix["priority"],
                    fix["title"],
                    fix["recommendation"],
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()

    return get_latest_consistency_report(user_id)


def get_latest_consistency_report(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM branding_consistency_audits
            WHERE user_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if not row:
            return {
                "has_audit": False,
                "overall_score": 0,
                "grade": "N/A",
                "dimension_scores": {},
                "fixes": [],
            }

        fix_rows = conn.execute(
            """
            SELECT * FROM branding_consistency_fixes
            WHERE audit_id = ?
            ORDER BY completed ASC, created_at ASC
            """,
            (row["audit_id"],),
        ).fetchall()
        fixes = [
            {
                "fix_id": r["fix_id"],
                "dimension": r["dimension"],
                "priority": r["priority"],
                "title": r["title"],
                "recommendation": r["recommendation"],
                "completed": bool(r["completed"]),
            }
            for r in fix_rows
        ]
        fixes.sort(key=lambda x: (x["completed"], PRIORITY_ORDER.get(x["priority"], 3)))

        return {
            "has_audit": True,
            "audit_id": row["audit_id"],
            "overall_score": row["overall_score"],
            "grade": row["grade"],
            "dimension_scores": json.loads(row["dimension_scores_json"]),
            "sources": json.loads(row["sources_json"]),
            "fixes": fixes,
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def toggle_fix_item(user_id: str, fix_id: str, completed: Optional[bool] = None) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM branding_consistency_fixes WHERE fix_id = ? AND user_id = ?",
            (fix_id, user_id),
        ).fetchone()
        if not row:
            raise BrandingConsistencyError("Fix item not found.", 404)
        new_val = (1 if completed else 0) if completed is not None else (0 if row["completed"] else 1)
        conn.execute(
            "UPDATE branding_consistency_fixes SET completed = ? WHERE fix_id = ?",
            (new_val, fix_id),
        )
        conn.commit()
        return {"fix_id": fix_id, "completed": bool(new_val)}
    finally:
        conn.close()


def set_recheck_cadence(user_id: str, cadence_days: int = 60) -> Dict[str, Any]:
    try:
        days = int(cadence_days)
    except (TypeError, ValueError):
        days = 60
    days = max(7, min(365, days))
    next_date = (_utc_now() + timedelta(days=days)).date().isoformat()
    now_iso = _utc_now().isoformat()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO branding_recheck_cadence (user_id, cadence_days, next_check_date, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                cadence_days = excluded.cadence_days,
                next_check_date = excluded.next_check_date,
                updated_at = excluded.updated_at
            """,
            (user_id, days, next_date, now_iso),
        )
        conn.commit()
    finally:
        conn.close()
    return {"user_id": user_id, "cadence_days": days, "next_check_date": next_date}


def get_recheck_cadence(user_id: str) -> Optional[Dict[str, Any]]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM branding_recheck_cadence WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
