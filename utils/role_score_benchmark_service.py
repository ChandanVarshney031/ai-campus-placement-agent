"""
Anonymized Score Distribution Benchmark by Target Role & Year (#2719).

Privacy-by-design invariants:
- Stores ONLY aggregate numeric score integers (0-100), normalized role key,
  graduation year, and irreversible SHA-256 hashes (for deduplication & opt-out removal).
- NEVER stores or returns any resume text, filename, job description, email, or name.
- Displays percentiles ONLY when `sample_size >= min_sample_size` (default 20).
- Supports immediate student opt-out, removing past contributions matching the
  student's hashed key while leaving individual identities unrecoverable.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from typing import Any, Dict, List, Optional

import config
from db.connection import get_db_connection
from utils.utc_datetime import utc_now_iso

MIN_BENCHMARK_SAMPLE_SIZE = 20
DEFAULT_GRAD_YEAR = 2026


def _hash_key(prefix: str, value: str) -> str:
    salt = str(getattr(config, "SECRET_KEY", "") or os.getenv("FLASK_SECRET_KEY", "campus-bench-salt"))
    digest = hashlib.sha256(f"{prefix}:{salt}:{value}".encode("utf-8")).hexdigest()
    return digest


def normalize_role_key(target_role: Optional[str]) -> str:
    clean = " ".join(str(target_role or "").strip().lower().split())
    return clean or "software engineer"


def format_role_display(target_role: Optional[str]) -> str:
    clean = " ".join(str(target_role or "").strip().split())
    return clean or "Software Engineer"


def normalize_grad_year(grad_year: Any) -> int:
    if grad_year is None or isinstance(grad_year, bool):
        return DEFAULT_GRAD_YEAR
    try:
        yr = int(str(grad_year).strip())
        if 2000 <= yr <= 2050:
            return yr
    except (TypeError, ValueError):
        pass
    return DEFAULT_GRAD_YEAR


def ensure_role_benchmark_tables(conn: sqlite3.Connection) -> None:
    """Creates anonymized score distribution and student opt-in preference tables."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS role_score_entries (
            contribution_hash TEXT PRIMARY KEY,
            owner_hash TEXT NOT NULL,
            role_key TEXT NOT NULL,
            role_display TEXT NOT NULL,
            grad_year INTEGER NOT NULL,
            score INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_rse_role_year "
        "ON role_score_entries(role_key, grad_year)"
    )
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_rse_owner_hash "
        "ON role_score_entries(owner_hash)"
    )

    cur.execute("""
        CREATE TABLE IF NOT EXISTS role_benchmark_preferences (
            student_id TEXT PRIMARY KEY,
            opted_in INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
    """)
    conn.commit()


def is_student_benchmark_opted_in(student_id: Optional[str]) -> bool:
    """Returns True unless the student explicitly opted out of benchmark contributions."""
    clean_id = str(student_id or "").strip()
    if not clean_id or clean_id == "guest":
        return False

    with get_db_connection() as conn:
        ensure_role_benchmark_tables(conn)
        row = conn.execute(
            "SELECT opted_in FROM role_benchmark_preferences WHERE student_id = ?",
            (clean_id,),
        ).fetchone()
        if row is None:
            return True
        return bool(row["opted_in"])


def set_student_benchmark_opt_in(student_id: str, opted_in: bool) -> Dict[str, Any]:
    """
    Updates a student's anonymized benchmark opt-in setting.
    When `opted_in=False`, immediately deletes their anonymized score rows.
    """
    clean_id = str(student_id or "").strip()
    if not clean_id or clean_id == "guest":
        raise ValueError("A signed-in student_id is required to update benchmark preferences.")

    enabled = bool(opted_in)
    now_iso = utc_now_iso()
    removed_count = 0

    with get_db_connection() as conn:
        ensure_role_benchmark_tables(conn)
        conn.execute(
            """
            INSERT INTO role_benchmark_preferences (student_id, opted_in, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                opted_in = excluded.opted_in,
                updated_at = excluded.updated_at
            """,
            (clean_id, 1 if enabled else 0, now_iso),
        )
        if not enabled:
            owner_hash = _hash_key("owner", clean_id)
            cur = conn.execute(
                "DELETE FROM role_score_entries WHERE owner_hash = ?",
                (owner_hash,),
            )
            removed_count = int(cur.rowcount or 0)
        conn.commit()

    return {
        "student_id": clean_id,
        "opted_in": enabled,
        "removed_contributions": removed_count,
        "updated_at": now_iso,
    }


def extract_score_from_analysis(results_dict: Optional[Dict[str, Any]]) -> Optional[int]:
    """Extracts a bounded integer score (0-100) from an analysis result payload."""
    if not isinstance(results_dict, dict):
        return None
    candidates = [
        results_dict.get("ats_score"),
        results_dict.get("match_score"),
        results_dict.get("overall_score"),
        (results_dict.get("job_match") or {}).get("match_percentage")
        if isinstance(results_dict.get("job_match"), dict)
        else None,
    ]
    for cand in candidates:
        if cand is not None and not isinstance(cand, bool):
            try:
                val = int(round(float(cand)))
                return max(0, min(100, val))
            except (TypeError, ValueError):
                continue
    return None


def record_anonymized_score_contribution(
    analysis_id: str,
    student_id: Optional[str],
    target_role: Optional[str],
    score: float,
    grad_year: Optional[int] = None,
    opted_in: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Records an anonymized score data point `(role_key, grad_year, score)` if opted in.
    Strictly excludes all resume, job description, and identity text.
    """
    clean_aid = str(analysis_id or "").strip()
    if not clean_aid:
        raise ValueError("analysis_id is required.")

    clean_student = str(student_id or "default_student").strip() or "default_student"
    allowed = is_student_benchmark_opted_in(clean_student) if opted_in is None else bool(opted_in)
    if not allowed:
        return {"recorded": False, "opted_out": True}

    bounded_score = max(0, min(100, int(round(float(score)))))
    role_key = normalize_role_key(target_role)
    role_display = format_role_display(target_role)
    year_val = normalize_grad_year(grad_year)
    contrib_hash = _hash_key("contrib", clean_aid)
    owner_hash = _hash_key("owner", clean_student)
    now_iso = utc_now_iso()

    with get_db_connection() as conn:
        ensure_role_benchmark_tables(conn)
        conn.execute(
            """
            INSERT INTO role_score_entries (
                contribution_hash, owner_hash, role_key, role_display,
                grad_year, score, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(contribution_hash) DO UPDATE SET
                role_key = excluded.role_key,
                role_display = excluded.role_display,
                grad_year = excluded.grad_year,
                score = excluded.score,
                created_at = excluded.created_at
            """,
            (contrib_hash, owner_hash, role_key, role_display, year_val, bounded_score, now_iso),
        )
        conn.commit()

    return {
        "recorded": True,
        "opted_out": False,
        "role_key": role_key,
        "grad_year": year_val,
        "score": bounded_score,
    }


def _compute_percentile_rank(sorted_scores: List[int], candidate_score: float) -> int:
    n = len(sorted_scores)
    if n == 0:
        return 0
    val = float(candidate_score)
    below = sum(1 for s in sorted_scores if s < val)
    equal = sum(1 for s in sorted_scores if s == val)
    pct = int(round(((below + 0.5 * equal) / n) * 100.0))
    return max(1, min(99, pct))


def _quantile(sorted_scores: List[int], q: float) -> int:
    if not sorted_scores:
        return 0
    idx = (len(sorted_scores) - 1) * q
    lo = int(idx)
    hi = min(len(sorted_scores) - 1, lo + 1)
    frac = idx - lo
    return int(round(sorted_scores[lo] * (1 - frac) + sorted_scores[hi] * frac))


def get_role_benchmark_percentile(
    target_role: Optional[str],
    candidate_score: float,
    grad_year: Optional[int] = None,
    min_sample_size: int = MIN_BENCHMARK_SAMPLE_SIZE,
) -> Dict[str, Any]:
    """
    Computes aggregate distribution statistics and percentile for `(target_role, grad_year)`.
    Never exposes individual scores and hides percentile unless `sample_size >= min_sample_size`.
    """
    role_key = normalize_role_key(target_role)
    role_display = format_role_display(target_role)
    year_val = normalize_grad_year(grad_year)
    required = max(1, int(min_sample_size))
    bounded_score = max(0, min(100, int(round(float(candidate_score)))))

    with get_db_connection() as conn:
        ensure_role_benchmark_tables(conn)
        rows = conn.execute(
            """
            SELECT score FROM role_score_entries
            WHERE role_key = ? AND grad_year = ?
            ORDER BY score ASC
            """,
            (role_key, year_val),
        ).fetchall()

    scores = [int(r["score"]) for r in rows]
    sample_size = len(scores)
    has_sufficient_data = sample_size >= required

    if not has_sufficient_data:
        return {
            "has_sufficient_data": False,
            "role": role_display,
            "role_key": role_key,
            "grad_year": year_val,
            "candidate_score": bounded_score,
            "sample_size": sample_size,
            "min_sample_size": required,
            "percentile": None,
            "top_percent_label": None,
            "avg_score": None,
            "median_score": None,
            "p25_score": None,
            "p75_score": None,
            "message": (
                f"Benchmark percentile unlocks once at least {required} opted-in analyses exist for "
                f"{role_display} ({year_val}) — currently {sample_size} of {required}."
            ),
        }

    percentile = _compute_percentile_rank(scores, bounded_score)
    top_pct = max(1, 100 - percentile)
    avg_score = round(sum(scores) / sample_size, 1)
    median_score = _quantile(scores, 0.5)
    p25 = _quantile(scores, 0.25)
    p75 = _quantile(scores, 0.75)

    buckets = [
        {"range": "0-24", "count": sum(1 for s in scores if s < 25)},
        {"range": "25-49", "count": sum(1 for s in scores if 25 <= s < 50)},
        {"range": "50-74", "count": sum(1 for s in scores if 50 <= s < 75)},
        {"range": "75-100", "count": sum(1 for s in scores if s >= 75)},
    ]

    return {
        "has_sufficient_data": True,
        "role": role_display,
        "role_key": role_key,
        "grad_year": year_val,
        "candidate_score": bounded_score,
        "sample_size": sample_size,
        "min_sample_size": required,
        "percentile": percentile,
        "top_percent_label": f"Top {top_pct}% ({percentile}th percentile)",
        "avg_score": avg_score,
        "median_score": median_score,
        "p25_score": p25,
        "p75_score": p75,
        "distribution_buckets": buckets,
        "message": (
            f"Your score of {bounded_score} ranks in the {percentile}th percentile "
            f"across {sample_size} anonymized opted-in analyses for {role_display} ({year_val})."
        ),
    }
