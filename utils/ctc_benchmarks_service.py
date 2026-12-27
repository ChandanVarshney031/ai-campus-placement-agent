"""
Anonymous Campus CTC Benchmarks & Moderation Service (#2386)
==========================================================
Collects strictly anonymous `(company, role, year, fixed_lpa, variable_lpa)`
compensation reports, flags statistical/structural outliers for admin review,
aggregates min/median/max ranges ONLY once a bucket meets `min_reports`, and
supports admin moderation (approve or remove) without ever storing or exposing
submitter identity.
"""

from __future__ import annotations

import os
import re
import sqlite3
import statistics
import uuid
from typing import Any, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now, utc_now_iso
from db.connection import open_sqlite_connection

DEFAULT_MIN_REPORTS = 3
MAX_COMPANY_LEN = 80
MAX_ROLE_LEN = 80
MIN_LPA = 0.5
MAX_REASONABLE_LPA = 300.0
EXTREME_OUTLIER_LPA = 120.0
EXTREME_VARIABLE_RATIO = 1.5

_SAFE_LABEL_RE = re.compile(r"\s+")


class CtcBenchmarkError(Exception):
    """Raised when benchmark inputs or moderation requests fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _normalize_text(value: str) -> str:
    return _SAFE_LABEL_RE.sub(" ", (value or "").strip()).lower()


def _clean_display_text(value: str, max_len: int, field_label: str) -> str:
    cleaned = _SAFE_LABEL_RE.sub(" ", str(value or "").strip())
    if not cleaned or len(cleaned) < 2:
        raise CtcBenchmarkError(f"{field_label} must be at least 2 characters.")
    if len(cleaned) > max_len:
        raise CtcBenchmarkError(f"{field_label} must be {max_len} characters or fewer.")
    # Guard against emails/URLs pasted into company or role fields to preserve anonymity
    if "@" in cleaned or "http://" in cleaned.lower() or "https://" in cleaned.lower():
        raise CtcBenchmarkError(f"{field_label} must not contain email addresses or personal URLs.")
    return cleaned


def _parse_year(raw_year: Any) -> int:
    current_year = utc_now().year
    try:
        year = int(raw_year)
    except (TypeError, ValueError) as exc:
        raise CtcBenchmarkError("Offer year must be a valid 4-digit integer.") from exc
    if year < 2018 or year > current_year + 2:
        raise CtcBenchmarkError(f"Offer year must be between 2018 and {current_year + 2}.")
    return year


def _parse_lpa(raw_val: Any, field_label: str, *, allow_zero: bool = False) -> float:
    try:
        num = round(float(raw_val), 2)
    except (TypeError, ValueError) as exc:
        raise CtcBenchmarkError(f"{field_label} must be a valid number in LPA.") from exc
    min_allowed = 0.0 if allow_zero else MIN_LPA
    if num < min_allowed or num > MAX_REASONABLE_LPA:
        raise CtcBenchmarkError(
            f"{field_label} must be between {min_allowed} and {MAX_REASONABLE_LPA} LPA."
        )
    return num


def get_ctc_benchmarks_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """
    Opens SQLite connection for anonymous CTC reports.
    Note: Schema deliberately excludes user_id, email, IP, or session columns so
    submissions cannot be traced back to any student.
    """
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS anonymous_ctc_reports (
            id TEXT PRIMARY KEY,
            company TEXT NOT NULL,
            company_norm TEXT NOT NULL,
            role TEXT NOT NULL,
            role_norm TEXT NOT NULL,
            offer_year INTEGER NOT NULL,
            fixed_lpa REAL NOT NULL,
            variable_lpa REAL NOT NULL,
            total_ctc_lpa REAL NOT NULL,
            is_outlier INTEGER NOT NULL DEFAULT 0,
            outlier_reason TEXT NOT NULL DEFAULT '',
            moderation_status TEXT NOT NULL DEFAULT 'approved',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_anon_ctc_bucket ON anonymous_ctc_reports(company_norm, role_norm, offer_year, moderation_status)"
    )
    return conn


def _detect_outlier(
    *,
    fixed_lpa: float,
    variable_lpa: float,
    total_ctc_lpa: float,
    peer_totals: List[float],
) -> Tuple[bool, str]:
    """
    Deterministically detects structural or statistical outliers for admin review.
    """
    if total_ctc_lpa >= EXTREME_OUTLIER_LPA:
        return True, f"Extreme reported total CTC ({total_ctc_lpa} LPA >= {EXTREME_OUTLIER_LPA} LPA threshold)."

    if fixed_lpa > 0 and variable_lpa > fixed_lpa * EXTREME_VARIABLE_RATIO:
        return (
            True,
            f"Variable pay ({variable_lpa} LPA) exceeds {int(EXTREME_VARIABLE_RATIO * 100)}% of fixed pay ({fixed_lpa} LPA).",
        )

    if len(peer_totals) >= 2:
        med = statistics.median(peer_totals)
        if med > 0 and (total_ctc_lpa > med * 2.1 or total_ctc_lpa < med * 0.45):
            return (
                True,
                f"Deviates sharply from cohort median ({total_ctc_lpa} LPA vs peer median {round(med, 2)} LPA).",
            )

    if len(peer_totals) >= 4:
        sorted_vals = sorted(peer_totals)
        q1_idx = len(sorted_vals) // 4
        q3_idx = (3 * len(sorted_vals)) // 4
        q1 = sorted_vals[q1_idx]
        q3 = sorted_vals[q3_idx]
        iqr = q3 - q1
        if iqr > 0:
            low_fence = max(0.0, q1 - 1.5 * iqr)
            high_fence = q3 + 1.5 * iqr
            if total_ctc_lpa < low_fence or total_ctc_lpa > high_fence:
                return (
                    True,
                    f"Outside statistical IQR fence [{round(low_fence, 2)}, {round(high_fence, 2)}] LPA.",
                )

    return False, ""


def submit_anonymous_ctc_report(
    payload: Dict[str, Any],
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validates and records an anonymous CTC report `(company, role, year, fixed, variable)`.
    Flags outliers automatically into `flagged` status for admin moderation.
    Returns zero submitter-identifying metadata.
    """
    if not isinstance(payload, dict):
        raise CtcBenchmarkError("Invalid JSON payload.")

    company = _clean_display_text(payload.get("company", ""), MAX_COMPANY_LEN, "Company")
    role = _clean_display_text(payload.get("role", ""), MAX_ROLE_LEN, "Role")
    year = _parse_year(payload.get("year"))
    fixed_lpa = _parse_lpa(payload.get("fixed_lpa"), "Fixed CTC (LPA)", allow_zero=False)
    variable_raw = payload.get("variable_lpa", 0.0)
    variable_lpa = _parse_lpa(
        0.0 if variable_raw in (None, "") else variable_raw,
        "Variable / Bonus CTC (LPA)",
        allow_zero=True,
    )
    total_ctc_lpa = round(fixed_lpa + variable_lpa, 2)

    company_norm = _normalize_text(company)
    role_norm = _normalize_text(role)

    conn = get_ctc_benchmarks_db_connection(db_path=db_path)
    try:
        peer_rows = conn.execute(
            """
            SELECT total_ctc_lpa
            FROM anonymous_ctc_reports
            WHERE company_norm = ? AND role_norm = ? AND offer_year = ? AND moderation_status = 'approved'
            """,
            (company_norm, role_norm, year),
        ).fetchall()
        peer_totals = [float(r["total_ctc_lpa"]) for r in peer_rows]

        # Fall back to company-level peers if role bucket has fewer than 2 items
        if len(peer_totals) < 2:
            company_rows = conn.execute(
                """
                SELECT total_ctc_lpa
                FROM anonymous_ctc_reports
                WHERE company_norm = ? AND moderation_status = 'approved'
                """,
                (company_norm,),
            ).fetchall()
            peer_totals = [float(r["total_ctc_lpa"]) for r in company_rows]

        is_outlier, outlier_reason = _detect_outlier(
            fixed_lpa=fixed_lpa,
            variable_lpa=variable_lpa,
            total_ctc_lpa=total_ctc_lpa,
            peer_totals=peer_totals,
        )

        moderation_status = "flagged" if is_outlier else "approved"
        report_id = f"ctc_{uuid.uuid4().hex[:12]}"
        created_at = utc_now_iso()

        conn.execute(
            """
            INSERT INTO anonymous_ctc_reports (
                id, company, company_norm, role, role_norm, offer_year,
                fixed_lpa, variable_lpa, total_ctc_lpa,
                is_outlier, outlier_reason, moderation_status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                company,
                company_norm,
                role,
                role_norm,
                year,
                fixed_lpa,
                variable_lpa,
                total_ctc_lpa,
                1 if is_outlier else 0,
                outlier_reason,
                moderation_status,
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "company": company,
        "role": role,
        "year": year,
        "fixed_lpa": fixed_lpa,
        "variable_lpa": variable_lpa,
        "total_ctc_lpa": total_ctc_lpa,
        "flagged_for_review": is_outlier,
        "outlier_reason": outlier_reason,
        "moderation_status": moderation_status,
    }


def _summarize_numbers(values: List[float]) -> Dict[str, float]:
    return {
        "min": round(min(values), 2),
        "median": round(statistics.median(values), 2),
        "max": round(max(values), 2),
    }


def list_aggregated_ctc_benchmarks(
    *,
    company_filter: str = "",
    role_filter: str = "",
    year_filter: Optional[int] = None,
    min_reports: int = DEFAULT_MIN_REPORTS,
    is_admin: bool = False,
    apply_privacy_counters: bool = False,
    counter_threshold: Optional[int] = None,
    counter_granularity: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Aggregates anonymous approved CTC reports by `(company, role, year)`.
    Ranges are ONLY disclosed when a bucket has at least `min_reports` reports;
    otherwise individual numbers and ranges remain hidden behind an anonymity threshold.
    When `apply_privacy_counters=True`, small counts show `"fewer than N"`, larger counts
    are rounded to `counter_granularity`, and raw exact counts are exposed only to admins.
    """
    from utils.privacy_counter_service import (
        format_privacy_counter,
        get_counter_threshold,
        get_privacy_counter_policy,
    )

    threshold = max(1, int(min_reports))
    effective_counter_threshold = (
        get_counter_threshold(counter_threshold)
        if apply_privacy_counters
        else threshold
    )
    conn = get_ctc_benchmarks_db_connection(db_path=db_path)
    try:
        rows = conn.execute(
            """
            SELECT company, company_norm, role, role_norm, offer_year,
                   fixed_lpa, variable_lpa, total_ctc_lpa
            FROM anonymous_ctc_reports
            WHERE moderation_status = 'approved'
            """
        ).fetchall()
    finally:
        conn.close()

    comp_q = _normalize_text(company_filter)
    role_q = _normalize_text(role_filter)

    buckets: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    for row in rows:
        if comp_q and comp_q not in row["company_norm"]:
            continue
        if role_q and role_q not in row["role_norm"]:
            continue
        if year_filter is not None and int(row["offer_year"]) != int(year_filter):
            continue

        key = (row["company_norm"], row["role_norm"], int(row["offer_year"]))
        b = buckets.setdefault(
            key,
            {
                "company": row["company"],
                "role": row["role"],
                "year": int(row["offer_year"]),
                "fixed_vals": [],
                "variable_vals": [],
                "total_vals": [],
            },
        )
        b["fixed_vals"].append(float(row["fixed_lpa"]))
        b["variable_vals"].append(float(row["variable_lpa"]))
        b["total_vals"].append(float(row["total_ctc_lpa"]))

    published_ranges: List[Dict[str, Any]] = []
    pending_buckets: List[Dict[str, Any]] = []

    for b in buckets.values():
        count = len(b["total_vals"])
        if count >= threshold:
            entry: Dict[str, Any] = {
                "company": b["company"],
                "role": b["role"],
                "year": b["year"],
                "threshold_met": True,
                "fixed_lpa": _summarize_numbers(b["fixed_vals"]),
                "variable_lpa": _summarize_numbers(b["variable_vals"]),
                "total_ctc_lpa": _summarize_numbers(b["total_vals"]),
            }
            if apply_privacy_counters:
                fc = format_privacy_counter(
                    count,
                    threshold=effective_counter_threshold,
                    granularity=counter_granularity,
                    is_admin=is_admin,
                )
                entry["report_count"] = fc["value"]
                entry["report_count_display"] = fc["display"]
                entry["is_suppressed"] = fc["is_suppressed"]
                if is_admin:
                    entry["report_count_raw"] = fc["raw_value"]
                entry["_sort_count"] = fc["raw_value"] if is_admin else (fc["value"] or 0)
            else:
                entry["report_count"] = count
                entry["_sort_count"] = count
            published_ranges.append(entry)
        else:
            p_entry: Dict[str, Any] = {
                "company": b["company"],
                "role": b["role"],
                "year": b["year"],
                "threshold_met": False,
            }
            if apply_privacy_counters:
                fc = format_privacy_counter(
                    count,
                    threshold=effective_counter_threshold,
                    granularity=counter_granularity,
                    is_admin=is_admin,
                )
                p_entry["report_count_display"] = fc["display"]
                p_entry["is_suppressed"] = fc["is_suppressed"]
                if is_admin:
                    p_entry["report_count"] = fc["raw_value"]
                    p_entry["report_count_raw"] = fc["raw_value"]
                    p_entry["reports_needed"] = threshold - count
                else:
                    p_entry["report_count"] = None
                    p_entry["reports_needed"] = None
            else:
                p_entry["report_count"] = count
                p_entry["reports_needed"] = threshold - count
            pending_buckets.append(p_entry)

    published_ranges.sort(key=lambda r: (-r["_sort_count"], r["company"].lower(), r["role"].lower(), -r["year"]))
    for entry in published_ranges:
        entry.pop("_sort_count", None)
    pending_buckets.sort(key=lambda r: (r["company"].lower(), r["role"].lower(), -r["year"]))

    result: Dict[str, Any] = {
        "min_reports_required": threshold,
        "published_count": len(published_ranges),
        "pending_count": len(pending_buckets),
        "benchmarks": published_ranges,
        "pending_buckets": pending_buckets,
    }
    if apply_privacy_counters:
        result["counter_policy"] = get_privacy_counter_policy(
            threshold=effective_counter_threshold,
            granularity=counter_granularity,
        )
    return result


def list_ctc_moderation_queue(
    *,
    status_filter: str = "flagged",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns anonymous CTC reports for administrator review (`flagged`, `approved`, `all`).
    """
    clean_status = str(status_filter or "flagged").strip().lower()
    if clean_status not in ("flagged", "approved", "removed", "all"):
        raise CtcBenchmarkError("Invalid moderation status filter.")

    conn = get_ctc_benchmarks_db_connection(db_path=db_path)
    try:
        counts_rows = conn.execute(
            """
            SELECT moderation_status, COUNT(*) AS cnt
            FROM anonymous_ctc_reports
            GROUP BY moderation_status
            """
        ).fetchall()
        summary = {"flagged": 0, "approved": 0, "removed": 0}
        for cr in counts_rows:
            if cr["moderation_status"] in summary:
                summary[cr["moderation_status"]] = int(cr["cnt"])

        if clean_status == "all":
            rows = conn.execute(
                """
                SELECT id, company, role, offer_year, fixed_lpa, variable_lpa,
                       total_ctc_lpa, is_outlier, outlier_reason, moderation_status, created_at
                FROM anonymous_ctc_reports
                ORDER BY is_outlier DESC, created_at DESC
                LIMIT 100
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, company, role, offer_year, fixed_lpa, variable_lpa,
                       total_ctc_lpa, is_outlier, outlier_reason, moderation_status, created_at
                FROM anonymous_ctc_reports
                WHERE moderation_status = ?
                ORDER BY created_at DESC
                LIMIT 100
                """,
                (clean_status,),
            ).fetchall()
    finally:
        conn.close()

    items = [
        {
            "id": row["id"],
            "company": row["company"],
            "role": row["role"],
            "year": int(row["offer_year"]),
            "fixed_lpa": float(row["fixed_lpa"]),
            "variable_lpa": float(row["variable_lpa"]),
            "total_ctc_lpa": float(row["total_ctc_lpa"]),
            "is_outlier": bool(row["is_outlier"]),
            "outlier_reason": row["outlier_reason"],
            "moderation_status": row["moderation_status"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]

    return {
        "status_filter": clean_status,
        "summary": summary,
        "items": items,
    }


def moderate_ctc_report(
    *,
    report_id: str,
    action: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes an admin moderation action (`approve` or `remove`) on a CTC report.
    `remove` permanently deletes the row from SQLite so it is removed cleanly.
    """
    clean_action = str(action or "").strip().lower()
    if clean_action not in ("approve", "remove"):
        raise CtcBenchmarkError("Moderation action must be 'approve' or 'remove'.")

    conn = get_ctc_benchmarks_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT id, company, role, offer_year, moderation_status FROM anonymous_ctc_reports WHERE id = ?",
            (str(report_id).strip(),),
        ).fetchone()
        if not row:
            raise CtcBenchmarkError(f"CTC report '{report_id}' not found.", status_code=404)

        if clean_action == "remove":
            conn.execute("DELETE FROM anonymous_ctc_reports WHERE id = ?", (row["id"],))
            conn.commit()
            return {
                "id": row["id"],
                "action": "remove",
                "moderation_status": "removed",
                "deleted": True,
            }

        conn.execute(
            "UPDATE anonymous_ctc_reports SET moderation_status = 'approved', is_outlier = 0 WHERE id = ?",
            (row["id"],),
        )
        conn.commit()
        return {
            "id": row["id"],
            "action": "approve",
            "moderation_status": "approved",
            "deleted": False,
        }
    finally:
        conn.close()
