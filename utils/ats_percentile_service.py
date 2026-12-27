"""
Anonymized College, Branch & Year ATS Score Percentile Service (#985)
=====================================================================
Helps students interpret an ATS score against peers in their exact
(college, branch, graduation_year) bucket without ever exposing individual
student scores, names, emails, or identifiers.

Privacy & Safety Guarantees:
1. Strict Opt-In (`opted_in = False` by default): no score is stored in the
   aggregate table unless the student explicitly turns the setting on.
2. Minimal Bucket Storage Only: stores keyed hash (for deduplication/removal),
   normalized college bucket, normalized branch bucket, graduation year, and
   integer ATS score (`0..100`) — zero names, emails, companies, or resumes.
3. Minimum Group Size Threshold (`MIN_GROUP_SIZE = 20`): percentiles and
   cohort distributions remain hidden unless the comparison bucket contains at
   least `MIN_GROUP_SIZE` opted-in students.
4. Instant Opt-Out Deletion: opting out deletes the student's row from
   `ats_anonymized_score_contributions` immediately.
5. Aggregate-Only Responses: no endpoint or service function exposes
   individual scores, handles, or lists.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))
        SECRET_KEY = os.getenv("SECRET_KEY", "dev-ats-percentile-salt")

from utils.utc_datetime import utc_now_iso

MIN_GROUP_SIZE = 20

BRANCH_ALIASES: Dict[str, str] = {
    "cs": "CSE",
    "cse": "CSE",
    "computer science": "CSE",
    "computer science and engineering": "CSE",
    "it": "IT",
    "information technology": "IT",
    "ece": "ECE",
    "electronics": "ECE",
    "electronics and communication": "ECE",
    "eee": "EEE",
    "electrical": "EEE",
    "electrical and electronics": "EEE",
    "mech": "MECH",
    "mechanical": "MECH",
    "mechanical engineering": "MECH",
    "civil": "CIVIL",
    "civil engineering": "CIVIL",
    "ai_ds": "AI_DS",
    "aids": "AI_DS",
    "data science": "AI_DS",
}

WHAT_IS_SHARED_EXPLANATION: Dict[str, Any] = {
    "summary": (
        "When enabled, only your latest ATS score number (0-100) along with your "
        "college, branch, and graduation year buckets are included in anonymized group statistics."
    ),
    "shared_fields": [
        "Latest overall ATS score (number from 0 to 100)",
        "College bucket (e.g., normalized institution name)",
        "Branch bucket (e.g., CSE, IT, ECE)",
        "Graduation year bucket (e.g., 2026)",
    ],
    "never_shared": [
        "Your name, email address, student ID, or resume text",
        "Target company names or individual application history",
        "Individual student scores or ranked lists (only group aggregates are shown)",
    ],
    "minimum_group_rule": (
        f"Your percentile is shown only once at least {MIN_GROUP_SIZE} opted-in students "
        "belong to your same college, branch, and graduation year group."
    ),
    "opt_out_rule": (
        "You can turn this off in Settings at any time; opting out immediately deletes your "
        "score contribution from all cohort aggregates."
    ),
}


class AtsPercentileError(Exception):
    """Domain validation error for ATS percentile operations."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _hash_student_key(student_id: str) -> str:
    secret = str(getattr(Config, "SECRET_KEY", "") or os.getenv("SECRET_KEY", "") or "ats-percentile-key")
    return hmac.new(
        secret.encode("utf-8"),
        student_id.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def normalize_college_bucket(raw_college: Any) -> str:
    cleaned = re.sub(r"\s+", " ", str(raw_college or "").strip())
    if not cleaned:
        return "unspecified"
    return cleaned.lower()[:120]


def normalize_branch_bucket(raw_branch: Any) -> str:
    cleaned = re.sub(r"\s+", " ", str(raw_branch or "").strip())
    if not cleaned:
        return "GENERAL"
    return BRANCH_ALIASES.get(cleaned.lower(), cleaned.upper()[:60])


def normalize_year_bucket(raw_year: Any) -> int:
    try:
        yr = int(raw_year)
        if 2000 <= yr <= 2035:
            return yr
    except (TypeError, ValueError):
        pass
    return 2026


def _clamp_score(raw_score: Any) -> Optional[int]:
    if raw_score is None or raw_score == "":
        return None
    try:
        val = int(round(float(raw_score)))
        return max(0, min(100, val))
    except (TypeError, ValueError):
        return None


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_ats_percentile_schema(conn)
    return conn


def ensure_ats_percentile_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ats_percentile_opt_in (
            student_id TEXT PRIMARY KEY,
            opted_in INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ats_anonymized_score_contributions (
            student_key_hash TEXT PRIMARY KEY,
            college_bucket TEXT NOT NULL,
            branch_bucket TEXT NOT NULL,
            year_bucket INTEGER NOT NULL,
            ats_score INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ats_pct_bucket
        ON ats_anonymized_score_contributions(college_bucket, branch_bucket, year_bucket)
        """
    )


def _lookup_student_bucket_and_latest_score(
    conn: sqlite3.Connection,
    student_id: str,
) -> Tuple[str, str, int, Optional[int]]:
    college = ""
    branch = ""
    grad_year: Any = None
    latest_score: Optional[int] = None

    has_profiles = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_profiles'"
    ).fetchone()
    if has_profiles:
        row = conn.execute(
            "SELECT college, department, grad_year FROM student_profiles WHERE student_id = ?",
            (student_id,),
        ).fetchone()
        if row:
            college = row["college"] or ""
            branch = row["department"] or ""
            grad_year = row["grad_year"]

    has_analyses = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='analyses'"
    ).fetchone()
    if has_analyses:
        a_row = conn.execute(
            """
            SELECT results_json FROM analyses
            WHERE student_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (student_id,),
        ).fetchone()
        if a_row and a_row["results_json"]:
            try:
                parsed = (
                    json.loads(a_row["results_json"])
                    if isinstance(a_row["results_json"], str)
                    else a_row["results_json"]
                )
            except json.JSONDecodeError:
                parsed = {}
            if isinstance(parsed, dict):
                ra = parsed.get("resume_analysis")
                candidate_score = (
                    parsed.get("ats_score")
                    or (ra.get("ats_score") if isinstance(ra, dict) else None)
                    or (parsed.get("ats_breakdown", {}).get("total_score") if isinstance(parsed.get("ats_breakdown"), dict) else None)
                )
                latest_score = _clamp_score(candidate_score)

    return (
        normalize_college_bucket(college),
        normalize_branch_bucket(branch),
        normalize_year_bucket(grad_year),
        latest_score,
    )


def get_student_ats_percentile_opt_in(
    student_id: Optional[str],
    *,
    db_path: Optional[str] = None,
) -> bool:
    clean_sid = str(student_id or "").strip()
    if not clean_sid:
        return False
    conn = _get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT opted_in FROM ats_percentile_opt_in WHERE student_id = ?",
            (clean_sid,),
        ).fetchone()
        return bool(row["opted_in"]) if row else False
    finally:
        conn.close()


def set_student_ats_percentile_opt_in(
    *,
    student_id: str,
    opted_in: bool,
    college: Optional[str] = None,
    branch: Optional[str] = None,
    grad_year: Optional[Any] = None,
    latest_ats_score: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Opts a student into or out of anonymized cohort ATS percentiles.
    Opting out immediately deletes their contribution from `ats_anonymized_score_contributions`.
    """
    clean_sid = str(student_id or "").strip()
    if not clean_sid:
        raise AtsPercentileError("student_id is required.", status_code=400)

    flag = bool(opted_in)
    now_iso = utc_now_iso()
    key_hash = _hash_student_key(clean_sid)

    conn = _get_db_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO ats_percentile_opt_in (student_id, opted_in, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    opted_in = excluded.opted_in,
                    updated_at = excluded.updated_at
                """,
                (clean_sid, 1 if flag else 0, now_iso),
            )

            contribution_stored = False
            if not flag:
                cur = conn.execute(
                    "DELETE FROM ats_anonymized_score_contributions WHERE student_key_hash = ?",
                    (key_hash,),
                )
                contribution_removed = cur.rowcount > 0
            else:
                contribution_removed = False
                db_college, db_branch, db_year, db_score = _lookup_student_bucket_and_latest_score(conn, clean_sid)
                eff_college = normalize_college_bucket(college) if college is not None else db_college
                eff_branch = normalize_branch_bucket(branch) if branch is not None else db_branch
                eff_year = normalize_year_bucket(grad_year) if grad_year is not None else db_year
                eff_score = _clamp_score(latest_ats_score) if latest_ats_score is not None else db_score

                if eff_score is not None:
                    conn.execute(
                        """
                        INSERT INTO ats_anonymized_score_contributions (
                            student_key_hash, college_bucket, branch_bucket, year_bucket, ats_score, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT(student_key_hash) DO UPDATE SET
                            college_bucket = excluded.college_bucket,
                            branch_bucket = excluded.branch_bucket,
                            year_bucket = excluded.year_bucket,
                            ats_score = excluded.ats_score,
                            updated_at = excluded.updated_at
                        """,
                        (key_hash, eff_college, eff_branch, eff_year, eff_score, now_iso),
                    )
                    contribution_stored = True
    finally:
        conn.close()

    return {
        "opted_in": flag,
        "contribution_stored": contribution_stored,
        "contribution_removed": contribution_removed,
        "updated_at": now_iso,
        "explanation": WHAT_IS_SHARED_EXPLANATION,
    }


def sync_latest_ats_contribution_if_opted_in(
    *,
    student_id: Optional[str],
    ats_score: Any,
    college: Optional[str] = None,
    branch: Optional[str] = None,
    grad_year: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> bool:
    """Updates anonymized score bucket ONLY if the student has opted in."""
    clean_sid = str(student_id or "").strip()
    score = _clamp_score(ats_score)
    if not clean_sid or score is None:
        return False

    if not get_student_ats_percentile_opt_in(clean_sid, db_path=db_path):
        return False

    res = set_student_ats_percentile_opt_in(
        student_id=clean_sid,
        opted_in=True,
        college=college,
        branch=branch,
        grad_year=grad_year,
        latest_ats_score=score,
        db_path=db_path,
    )
    return bool(res.get("contribution_stored"))


def _compute_quantile(sorted_scores: List[int], q: float) -> float:
    n = len(sorted_scores)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_scores[0])
    pos = q * (n - 1)
    low = int(pos)
    high = min(n - 1, low + 1)
    frac = pos - low
    return round(sorted_scores[low] * (1.0 - frac) + sorted_scores[high] * frac, 1)


def get_anonymized_bucket_percentile(
    *,
    ats_score: Any,
    college: Optional[str] = None,
    branch: Optional[str] = None,
    grad_year: Optional[Any] = None,
    student_id: Optional[str] = None,
    min_group_size: int = MIN_GROUP_SIZE,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Computes strictly aggregate-only cohort statistics & student percentile for
    `(college_bucket, branch_bucket, year_bucket)` when `group_size >= min_group_size`.
    Never exposes individual scores, student names, or contributor records.
    """
    score = _clamp_score(ats_score)
    min_size = max(1, int(min_group_size or MIN_GROUP_SIZE))

    opted_in = get_student_ats_percentile_opt_in(student_id, db_path=db_path) if student_id else False
    conn = _get_db_connection(db_path)
    try:
        db_college, db_branch, db_year, db_score = (
            _lookup_student_bucket_and_latest_score(conn, str(student_id).strip())
            if student_id
            else ("unspecified", "GENERAL", 2026, None)
        )
        eff_college = normalize_college_bucket(college) if college is not None else db_college
        eff_branch = normalize_branch_bucket(branch) if branch is not None else db_branch
        eff_year = normalize_year_bucket(grad_year) if grad_year is not None else db_year
        eff_score = score if score is not None else db_score

        rows = conn.execute(
            """
            SELECT ats_score
            FROM ats_anonymized_score_contributions
            WHERE college_bucket = ? AND branch_bucket = ? AND year_bucket = ?
            ORDER BY ats_score ASC
            """,
            (eff_college, eff_branch, eff_year),
        ).fetchall()
        scores = [int(r["ats_score"]) for r in rows]
    finally:
        conn.close()

    group_size = len(scores)
    bucket_label = (
        f"{eff_college.title() if eff_college != 'unspecified' else 'All Colleges'} • {eff_branch} ({eff_year})"
    )

    if group_size < min_size:
        return {
            "opted_in": opted_in,
            "eligible_to_display": False,
            "reason": "below_minimum_group_size",
            "message": (
                f"Percentiles appear once at least {min_size} opted-in students share your "
                f"{eff_branch} ({eff_year}) college cohort (currently {group_size})."
            ),
            "group_size": group_size,
            "min_group_size": min_size,
            "college_bucket": eff_college,
            "branch_bucket": eff_branch,
            "year_bucket": eff_year,
            "bucket_label": bucket_label,
            "percentile": None,
            "median_score": None,
            "mean_score": None,
            "typical_range": None,
            "interpretation": None,
        }

    if eff_score is None:
        return {
            "opted_in": opted_in,
            "eligible_to_display": False,
            "reason": "no_score",
            "message": "Run a resume analysis first to compare your ATS score against your cohort.",
            "group_size": group_size,
            "min_group_size": min_size,
            "college_bucket": eff_college,
            "branch_bucket": eff_branch,
            "year_bucket": eff_year,
            "bucket_label": bucket_label,
            "percentile": None,
            "median_score": None,
            "mean_score": None,
            "typical_range": None,
            "interpretation": None,
        }

    count_leq = sum(1 for s in scores if s <= eff_score)
    percentile = max(1, min(99, int(round((count_leq / float(group_size)) * 100.0))))
    median_score = _compute_quantile(scores, 0.50)
    p25 = int(round(_compute_quantile(scores, 0.25)))
    p75 = int(round(_compute_quantile(scores, 0.75)))
    mean_score = round(sum(scores) / float(group_size), 1)

    if eff_score >= p75:
        interpretation = "Above typical for your college and branch"
    elif eff_score >= p25:
        interpretation = "Typical for your college and branch"
    else:
        interpretation = "Below typical for your college and branch"

    return {
        "opted_in": opted_in,
        "eligible_to_display": True,
        "reason": "ok",
        "message": (
            f"Your ATS score ({eff_score}/100) is at the {percentile}th percentile among "
            f"{group_size} opted-in peers in {bucket_label}."
        ),
        "group_size": group_size,
        "min_group_size": min_size,
        "college_bucket": eff_college,
        "branch_bucket": eff_branch,
        "year_bucket": eff_year,
        "bucket_label": bucket_label,
        "percentile": percentile,
        "median_score": median_score,
        "mean_score": mean_score,
        "typical_range": f"{p25}-{p75}",
        "interpretation": interpretation,
    }
