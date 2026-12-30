"""
Placement Preparation Progress Tracker Aggregation Service
===========================================================
Read-only, student-scoped aggregation service that consolidates genuine records
across:
- Resume analyses (`analyses`)
- Mock interviews (`interviews` joined with `analyses`, optional `interview_answers`)
- Coding practice submissions (`coding_submissions`)
- Aptitude & reasoning assessments (`aptitude_attempts`, reusing `aptitude_service`)
- Preparation roadmap completion (`analyses.results_json` + synced `roadmap_task_progress`,
  plus optional `roadmap_week_checkpoints` and `student_learning_resource_progress`)
- Weekly activity summary (user-timezone-aware, zero double-counting)
- Deterministic, record-traceable performance insights
- Unified preparation activity timeline (reusing `readiness_timeline_service`)

Missing data semantics:
- `None` means valid assessment data is unavailable (never coerced to `0`).
- `0` means a valid measurement with zero recorded items/activities.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from db.connection import get_connection, get_table_columns, table_exists, transaction
from utils.aptitude_service import WEAK_TOPIC_THRESHOLD_PCT, get_student_aptitude_summary
from utils.demo_mode import get_synthetic_sample_analysis
from utils.readiness_timeline_service import get_placement_activity_timeline
from utils.user_timezone_service import get_user_timezone
from utils.utc_datetime import (
    convert_utc_for_display,
    parse_utc_timestamp,
    reference_date_for_timezone,
    utc_now,
)

logger = logging.getLogger(__name__)

# Transparent, documented initial weighting for indicative overall readiness.
READINESS_WEIGHTS: Dict[str, float] = {
    "resume": 0.25,
    "interviews": 0.25,
    "coding": 0.30,
    "aptitude": 0.20,
}

READINESS_LABELS: Dict[str, str] = {
    "resume": "Resume Readiness (ATS Score)",
    "interviews": "Interview Readiness (Completed Avg)",
    "coding": "Coding Practice (Submission Pass Rate)",
    "aptitude": "Aptitude Readiness (Attempt Avg)",
}

DISCLAIMER_TEXT = (
    "Overall readiness is an indicative weighted summary of your recorded assessments. "
    "It is not a scientifically validated probability of campus placement."
)

VALID_DATE_RANGES = {"7d": 7, "30d": 30, "90d": 90, "all": None}
VALID_WEEK_PERIODS = {"last_7_days", "current_week", "previous_week"}
DEFAULT_HISTORY_LIMIT = 50
MAX_HISTORY_LIMIT = 200
MAX_SYNC_TASKS = 200
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")

_DIFFICULTY_CATALOG_CACHE: Optional[Dict[str, str]] = None


# ==============================================================================
# Parsing, Bounds & Validation Helpers
# ==============================================================================


def _clamp_limit(limit: Optional[int], default: int = DEFAULT_HISTORY_LIMIT) -> int:
    try:
        val = int(limit) if limit is not None else default
    except (TypeError, ValueError):
        val = default
    return max(1, min(val, MAX_HISTORY_LIMIT))


def _clamp_offset(offset: Optional[int]) -> int:
    try:
        val = int(offset) if offset is not None else 0
    except (TypeError, ValueError):
        val = 0
    return max(0, val)


def _to_valid_score(
    value: Any,
    *,
    min_val: float = 0.0,
    max_val: float = 100.0,
) -> Optional[float]:
    """Convert numeric score to rounded float in [min_val, max_val]; return None if missing/invalid."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num) or num < min_val or num > max_val:
        return None
    return round(num, 1)


def _safe_json_loads(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, type(fallback)):
        return raw
    if not raw or not isinstance(raw, str):
        return fallback
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(fallback)) else fallback
    except (json.JSONDecodeError, TypeError, ValueError):
        return fallback


def _normalize_date_range(date_range: Optional[str]) -> str:
    raw = str(date_range or "all").strip().lower()
    return raw if raw in VALID_DATE_RANGES else "all"


def _normalize_week_period(week_period: Optional[str]) -> str:
    raw = str(week_period or "last_7_days").strip().lower()
    return raw if raw in VALID_WEEK_PERIODS else "last_7_days"


def _resolve_range_start_date(
    date_range: str,
    today_local: dt.date,
) -> Optional[dt.date]:
    days = VALID_DATE_RANGES.get(date_range)
    if days is None:
        return None
    return today_local - dt.timedelta(days=days - 1)


def _to_local_date(val: Any, tz_name: str) -> Optional[dt.date]:
    """Convert any stored UTC/ISO/date-only value into a calendar date in `tz_name`."""
    if val is None or val == "":
        return None
    if isinstance(val, str):
        text = val.strip()
        if len(text) == 10 and text.count("-") == 2:
            try:
                return dt.date.fromisoformat(text)
            except ValueError:
                pass
    local_dt = convert_utc_for_display(val, timezone_name=tz_name)
    return local_dt.date() if local_dt is not None else None


def _to_iso_timestamp(val: Any) -> Optional[str]:
    parsed = parse_utc_timestamp(val)
    return parsed.isoformat() if parsed is not None else None


def _in_date_range(
    item_date: Optional[dt.date],
    start_date: Optional[dt.date],
    end_date: Optional[dt.date] = None,
) -> bool:
    if start_date is None and end_date is None:
        return True
    if item_date is None:
        return False
    if start_date is not None and item_date < start_date:
        return False
    if end_date is not None and item_date > end_date:
        return False
    return True


def _resolve_user_tz(
    student_id: str,
    *,
    timezone_override: Optional[str] = None,
    browser_timezone: Optional[str] = None,
    db_path: Optional[str] = None,
) -> str:
    if timezone_override:
        try:
            return get_user_timezone(
                student_id,
                browser_timezone=timezone_override,
                fallback_timezone="UTC",
                db_path=db_path,
            )
        except Exception:
            pass
    try:
        return get_user_timezone(
            student_id,
            browser_timezone=browser_timezone,
            fallback_timezone="Asia/Kolkata",
            db_path=db_path,
        )
    except Exception:
        return "UTC"


def _register_catalog_titles(
    mapping: Dict[str, str],
    items: Sequence[Any],
) -> None:
    for item in items:
        if not isinstance(item, dict):
            continue
        clean_title = str(item.get("title") or "").strip().lower()
        clean_diff = str(item.get("difficulty") or "").strip().capitalize()
        if clean_title and clean_diff in {"Easy", "Medium", "Hard"}:
            mapping.setdefault(clean_title, clean_diff)


def _load_coding_difficulty_map() -> Dict[str, str]:
    """Build normalized problem title -> difficulty lookup from existing catalogs only."""
    global _DIFFICULTY_CATALOG_CACHE
    if _DIFFICULTY_CATALOG_CACHE is not None:
        return _DIFFICULTY_CATALOG_CACHE

    mapping: Dict[str, str] = {}
    try:
        from agents.coding_practice_agent import DSA_PROBLEMS_CATALOG

        _register_catalog_titles(mapping, DSA_PROBLEMS_CATALOG)
    except Exception as exc:
        logger.debug("Could not load DSA_PROBLEMS_CATALOG: %s", exc)

    try:
        from agents.coding_agent import DEFAULT_CODING_CHALLENGES

        _register_catalog_titles(mapping, list(DEFAULT_CODING_CHALLENGES.values()))
    except Exception as exc:
        logger.debug("Could not load DEFAULT_CODING_CHALLENGES: %s", exc)

    try:
        oa_path = Path(__file__).resolve().parent.parent / "data" / "oa_coding_problems.json"
        if oa_path.is_file():
            payload = json.loads(oa_path.read_text(encoding="utf-8"))
            _register_catalog_titles(mapping, payload.get("problems") or [])
    except Exception as exc:
        logger.debug("Could not load oa_coding_problems.json: %s", exc)

    _DIFFICULTY_CATALOG_CACHE = mapping
    return mapping


def _resolve_problem_difficulty(title: str, difficulty_map: Dict[str, str]) -> str:
    clean = str(title or "").strip().lower()
    if not clean:
        return "Unspecified"
    if clean in difficulty_map:
        return difficulty_map[clean]
    if " - " in clean:
        prefix = clean.split(" - ", 1)[0].strip()
        if prefix in difficulty_map:
            return difficulty_map[prefix]
    return "Unspecified"


# ==============================================================================
# Roadmap Task Extraction (Matches dashboard.html Checkbox ID Scheme)
# ==============================================================================


def _extract_roadmap_tasks(learning_roadmap: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Extract canonical weeks and task items matching dashboard.js task IDs."""
    if not isinstance(learning_roadmap, list):
        return [], []

    weeks_out: List[Dict[str, Any]] = []
    all_tasks: List[Dict[str, Any]] = []

    for idx, week in enumerate(learning_roadmap, start=1):
        if not isinstance(week, dict):
            continue
        week_label = str(week.get("week") or f"Week {idx}").strip()
        week_id = week_label.replace(" ", "_")
        week_tasks: List[Dict[str, Any]] = []

        def _append_group(items: Any, prefix: str, category: str) -> None:
            if not isinstance(items, list):
                return
            for item_idx, text in enumerate(items, start=1):
                clean_text = str(text or "").strip()
                if not clean_text:
                    continue
                task_id = f"{week_id}_{prefix}_{item_idx}"
                task_obj = {
                    "task_id": task_id,
                    "week": week_label,
                    "week_id": week_id,
                    "category": category,
                    "title": clean_text,
                }
                week_tasks.append(task_obj)
                all_tasks.append(task_obj)

        _append_group(week.get("topics"), "top", "Topic")
        _append_group(week.get("coding_practice"), "code", "Coding Practice")

        if not week.get("practice_task"):
            _append_group(week.get("mini_projects"), "proj", "Mini Project")
        if not week.get("resource_types"):
            _append_group(week.get("interview_questions"), "q", "Interview Question")

        weeks_out.append(
            {
                "week": week_label,
                "week_id": week_id,
                "estimated_hours": week.get("estimated_hours"),
                "tasks": week_tasks,
            }
        )

    return weeks_out, all_tasks


# ==============================================================================
# Individual Module Collectors (Read-Only, Student-Scoped, Failure-Isolated)
# ==============================================================================


def _extract_ats_score_from_results(results: Dict[str, Any]) -> Optional[float]:
    res_block = results.get("resume_analysis")
    if isinstance(res_block, dict):
        score = _to_valid_score(res_block.get("ats_score"))
        if score is not None:
            return score
    return _to_valid_score(results.get("ats_score"))


def _extract_match_score_from_results(results: Dict[str, Any]) -> Optional[float]:
    match_block = results.get("job_match")
    if isinstance(match_block, dict):
        score = _to_valid_score(match_block.get("match_percentage"))
        if score is not None:
            return score
    return _to_valid_score(results.get("match_percentage"))


def _collect_resume_section(
    conn: Any,
    student_id: str,
    tz_name: str,
    *,
    start_date: Optional[dt.date] = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> Tuple[Dict[str, Any], List[dt.date], Optional[Dict[str, Any]]]:
    """Collect resume analysis history and ATS progression without exposing resume text."""
    default_out: Dict[str, Any] = {
        "total_analyses": 0,
        "all_time_total": 0,
        "latest_ats_score": None,
        "previous_ats_score": None,
        "ats_score_delta": None,
        "highest_ats_score": None,
        "latest_match_percentage": None,
        "history": [],
        "available": True,
    }
    cursor = conn.cursor()
    if not table_exists(cursor, "analyses"):
        default_out["available"] = False
        return default_out, [], None

    cols = set(get_table_columns(cursor, "analyses"))
    select_cols = [
        "id",
        "resume_filename" if "resume_filename" in cols else "'' AS resume_filename",
        "company_name" if "company_name" in cols else "'' AS company_name",
        "results_json" if "results_json" in cols else "'{}' AS results_json",
        "version_number" if "version_number" in cols else "1 AS version_number",
        "target_role" if "target_role" in cols else "'' AS target_role",
        "created_at" if "created_at" in cols else "NULL AS created_at",
    ]
    cursor.execute(
        f"""
        SELECT {", ".join(select_cols)}
        FROM analyses
        WHERE student_id = ?
        ORDER BY created_at DESC, version_number DESC
        LIMIT ?
        """,
        (student_id, MAX_HISTORY_LIMIT),
    )
    rows = cursor.fetchall()

    # Exact total count independent of bounded row fetch
    cursor.execute("SELECT COUNT(*) FROM analyses WHERE student_id = ?", (student_id,))
    all_time_total = int(cursor.fetchone()[0] or 0)

    all_records: List[Dict[str, Any]] = []
    all_dates: List[dt.date] = []
    latest_roadmap_row: Optional[Dict[str, Any]] = None

    for row in rows:
        results = _safe_json_loads(row["results_json"], {})
        local_date = _to_local_date(row["created_at"], tz_name)
        if local_date is not None:
            all_dates.append(local_date)

        ats_score = _extract_ats_score_from_results(results)
        match_pct = _extract_match_score_from_results(results)
        target_role = (
            row["target_role"]
            or results.get("target_role")
            or (results.get("job_match") or {}).get("target_role")
            or None
        )
        company = (row["company_name"] or "").strip() or None
        roadmap = results.get("learning_roadmap")
        if latest_roadmap_row is None and isinstance(roadmap, list) and roadmap:
            latest_roadmap_row = {
                "analysis_id": row["id"],
                "company_name": company or "General Preparation",
                "target_role": target_role,
                "learning_roadmap": roadmap,
            }

        all_records.append(
            {
                "analysis_id": row["id"],
                "version_number": row["version_number"] or 1,
                "date": local_date.isoformat() if local_date else None,
                "timestamp": _to_iso_timestamp(row["created_at"]),
                "ats_score": ats_score,
                "match_percentage": match_pct,
                "company_name": company,
                "target_role": str(target_role).strip() if target_role else None,
                "resume_filename": str(row["resume_filename"] or "").strip() or None,
                "_local_date": local_date,
            }
        )

    filtered = [r for r in all_records if _in_date_range(r["_local_date"], start_date)]
    # Sort oldest -> newest for delta computation & trend chart rendering
    chronological = list(reversed(filtered))
    prev_valid_ats: Optional[float] = None
    history_clean: List[Dict[str, Any]] = []
    for rec in chronological:
        cur_ats = rec["ats_score"]
        delta = (
            round(cur_ats - prev_valid_ats, 1)
            if cur_ats is not None and prev_valid_ats is not None
            else None
        )
        if cur_ats is not None:
            prev_valid_ats = cur_ats
        entry = {k: v for k, v in rec.items() if k != "_local_date"}
        entry["delta_from_previous"] = delta
        history_clean.append(entry)

    bounded_history = history_clean[-limit:] if len(history_clean) > limit else history_clean
    valid_ats = [h["ats_score"] for h in history_clean if h["ats_score"] is not None]
    valid_match = [h["match_percentage"] for h in history_clean if h["match_percentage"] is not None]

    latest_ats = valid_ats[-1] if valid_ats else None
    previous_ats = valid_ats[-2] if len(valid_ats) >= 2 else None
    ats_delta = round(latest_ats - previous_ats, 1) if latest_ats is not None and previous_ats is not None else None

    return (
        {
            "total_analyses": len(filtered) if start_date is not None else all_time_total,
            "all_time_total": all_time_total,
            "latest_ats_score": latest_ats,
            "previous_ats_score": previous_ats,
            "ats_score_delta": ats_delta,
            "highest_ats_score": max(valid_ats) if valid_ats else None,
            "latest_match_percentage": valid_match[-1] if valid_match else None,
            "history": bounded_history,
            "available": True,
        },
        all_dates,
        latest_roadmap_row,
    )


def _compute_interview_session_score(
    answers: Sequence[Any],
    results_json: Any,
) -> Optional[float]:
    """Compute a session's numeric score (0-100) from answers or summary fallback; None if absent."""
    answer_scores: List[float] = []
    for ans in answers:
        if not isinstance(ans, dict):
            continue
        eval_data = ans.get("evaluation") if isinstance(ans.get("evaluation"), dict) else {}
        explicit = (
            _to_valid_score(ans.get("score"))
            if _to_valid_score(ans.get("score")) is not None
            else _to_valid_score(eval_data.get("score"))
        )
        if explicit is None:
            explicit = _to_valid_score(eval_data.get("overall_score"))
        if explicit is not None:
            answer_scores.append(explicit)
            continue
        parts = [
            _to_valid_score(eval_data.get(k))
            for k in ("technical_accuracy", "communication_score", "confidence_score", "verbal_clarity_score")
        ]
        valid_parts = [p for p in parts if p is not None]
        if valid_parts:
            answer_scores.append(round(sum(valid_parts) / len(valid_parts), 1))

    if answer_scores:
        return round(sum(answer_scores) / len(answer_scores), 1)

    parsed_results = _safe_json_loads(results_json, {})
    summary = parsed_results.get("summary")
    if isinstance(summary, dict):
        return _to_valid_score(summary.get("overall_score"))
    return None


def _collect_interviews_section(
    conn: Any,
    student_id: str,
    tz_name: str,
    *,
    start_date: Optional[dt.date] = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> Tuple[Dict[str, Any], List[dt.date]]:
    """Collect mock interview metrics using completed sessions strictly for score aggregates."""
    default_out: Dict[str, Any] = {
        "total_sessions": 0,
        "all_time_total": 0,
        "completed_sessions": 0,
        "in_progress_sessions": 0,
        "average_score": None,
        "latest_score": None,
        "previous_score": None,
        "score_delta": None,
        "highest_score": None,
        "history": [],
        "available": True,
    }
    cursor = conn.cursor()
    if not table_exists(cursor, "interviews") or not table_exists(cursor, "analyses"):
        default_out["available"] = False
        return default_out, []

    interview_cols = set(get_table_columns(cursor, "interviews"))
    analysis_cols = set(get_table_columns(cursor, "analyses"))
    style_expr = "i.interviewer_style" if "interviewer_style" in interview_cols else "'friendly' AS interviewer_style"
    role_expr = "a.target_role" if "target_role" in analysis_cols else "'' AS target_role"
    company_expr = "a.company_name" if "company_name" in analysis_cols else "'' AS company_name"
    created_expr = "a.created_at" if "created_at" in analysis_cols else "NULL AS created_at"

    # Pull latest answer timestamp per session when interview_answers exists (no N+1 query)
    answer_ts_map: Dict[str, str] = {}
    if table_exists(cursor, "interview_answers"):
        try:
            cursor.execute(
                """
                SELECT ia.session_id, MAX(ia.submitted_at) AS last_submitted_at
                FROM interview_answers ia
                JOIN analyses a ON ia.analysis_id = a.id
                WHERE a.student_id = ?
                GROUP BY ia.session_id
                """,
                (student_id,),
            )
            for row in cursor.fetchall():
                if row["last_submitted_at"]:
                    answer_ts_map[str(row["session_id"])] = str(row["last_submitted_at"])
        except Exception as exc:
            logger.debug("Skipping interview_answers timestamp lookup: %s", exc)

    cursor.execute(
        f"""
        SELECT i.id, i.analysis_id, i.completed, i.questions_json, i.answers_json,
               {style_expr}, {company_expr}, {role_expr}, a.results_json, {created_expr}
        FROM interviews i
        JOIN analyses a ON i.analysis_id = a.id
        WHERE a.student_id = ?
        ORDER BY a.created_at DESC, i.id DESC
        LIMIT ?
        """,
        (student_id, MAX_HISTORY_LIMIT),
    )
    rows = cursor.fetchall()

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM interviews i
        JOIN analyses a ON i.analysis_id = a.id
        WHERE a.student_id = ?
        """,
        (student_id,),
    )
    all_time_total = int(cursor.fetchone()[0] or 0)

    records: List[Dict[str, Any]] = []
    completed_dates: List[dt.date] = []

    for row in rows:
        questions = _safe_json_loads(row["questions_json"], [])
        answers = _safe_json_loads(row["answers_json"], [])
        completed = bool(row["completed"])
        raw_ts = answer_ts_map.get(str(row["id"])) or row["created_at"]
        local_date = _to_local_date(raw_ts, tz_name)
        if completed and local_date is not None:
            completed_dates.append(local_date)

        score = _compute_interview_session_score(answers, row["results_json"])
        records.append(
            {
                "session_id": row["id"],
                "analysis_id": row["analysis_id"],
                "company_name": str(row["company_name"] or "").strip() or "General",
                "target_role": str(row["target_role"] or "").strip() or None,
                "date": local_date.isoformat() if local_date else None,
                "timestamp": _to_iso_timestamp(raw_ts),
                "completed": completed,
                "status": "completed" if completed else "in_progress",
                "score": score,
                "total_questions": len(questions),
                "answered_questions": len(answers),
                "interviewer_style": str(row["interviewer_style"] or "friendly"),
                "_local_date": local_date,
            }
        )

    filtered = [r for r in records if _in_date_range(r["_local_date"], start_date)]
    completed_rows = [r for r in filtered if r["completed"]]
    completed_scored = [
        r for r in sorted(completed_rows, key=lambda x: (x["date"] or "", x["timestamp"] or ""))
        if r["score"] is not None
    ]
    scores = [float(r["score"]) for r in completed_scored]

    avg_score = round(sum(scores) / len(scores), 1) if scores else None
    latest_score = scores[-1] if scores else None
    previous_score = scores[-2] if len(scores) >= 2 else None
    score_delta = (
        round(latest_score - previous_score, 1)
        if latest_score is not None and previous_score is not None
        else None
    )
    highest_score = max(scores) if scores else None

    chronological = [
        {k: v for k, v in r.items() if k != "_local_date"}
        for r in sorted(filtered, key=lambda x: (x["date"] or "", x["timestamp"] or ""))
    ]
    bounded_history = chronological[-limit:] if len(chronological) > limit else chronological

    return (
        {
            "total_sessions": len(filtered) if start_date is not None else all_time_total,
            "all_time_total": all_time_total,
            "completed_sessions": len(completed_rows),
            "in_progress_sessions": len(filtered) - len(completed_rows),
            "average_score": avg_score,
            "latest_score": latest_score,
            "previous_score": previous_score,
            "score_delta": score_delta,
            "highest_score": highest_score,
            "history": bounded_history,
            "available": True,
        },
        completed_dates,
    )


def _collect_coding_section(
    conn: Any,
    student_id: str,
    tz_name: str,
    *,
    start_date: Optional[dt.date] = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> Tuple[Dict[str, Any], List[dt.date]]:
    """Collect coding submission stats, distinguishing unique solved problems from submissions."""
    default_out: Dict[str, Any] = {
        "total_attempts": 0,
        "all_time_total": 0,
        "unique_attempted_problems": 0,
        "solved_count": 0,
        "passed_submissions": 0,
        "success_rate": None,
        "solved_problem_rate": None,
        "has_reliable_solved_status": False,
        "status_note": None,
        "difficulty_breakdown": {
            "Easy": {"attempted": 0, "solved": 0},
            "Medium": {"attempted": 0, "solved": 0},
            "Hard": {"attempted": 0, "solved": 0},
            "Unspecified": {"attempted": 0, "solved": 0},
        },
        "difficulty_note": (
            "Difficulty is matched against the platform's curated problem catalogs; "
            "custom or external problem titles appear under Unspecified."
        ),
        "history": [],
        "available": True,
    }
    cursor = conn.cursor()
    if not table_exists(cursor, "coding_submissions"):
        default_out["available"] = False
        default_out["status_note"] = "Coding submissions table is not available in this deployment."
        return default_out, []

    cols = set(get_table_columns(cursor, "coding_submissions"))
    has_passed_col = "passed" in cols
    default_out["has_reliable_solved_status"] = has_passed_col
    if not has_passed_col:
        default_out["status_note"] = (
            "Pass/fail status is unavailable in this schema; showing submission attempts only."
        )

    select_cols = [
        "id",
        "question_title" if "question_title" in cols else "'Coding Problem' AS question_title",
        "company_name" if "company_name" in cols else "'General' AS company_name",
        "language" if "language" in cols else "'' AS language",
        "passed" if has_passed_col else "NULL AS passed",
        "score" if "score" in cols else "NULL AS score",
        "tests_passed" if "tests_passed" in cols else "NULL AS tests_passed",
        "total_tests" if "total_tests" in cols else "NULL AS total_tests",
        "submitted_at" if "submitted_at" in cols else "NULL AS submitted_at",
    ]
    cursor.execute(
        f"""
        SELECT {", ".join(select_cols)}
        FROM coding_submissions
        WHERE student_id = ?
        ORDER BY submitted_at DESC, id DESC
        LIMIT ?
        """,
        (student_id, MAX_HISTORY_LIMIT),
    )
    rows = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) FROM coding_submissions WHERE student_id = ?", (student_id,))
    all_time_total = int(cursor.fetchone()[0] or 0)

    difficulty_map = _load_coding_difficulty_map()
    all_records: List[Dict[str, Any]] = []
    all_dates: List[dt.date] = []

    for row in rows:
        local_date = _to_local_date(row["submitted_at"], tz_name)
        if local_date is not None:
            all_dates.append(local_date)
        title = str(row["question_title"] or "").strip() or "Coding Problem"
        diff = _resolve_problem_difficulty(title, difficulty_map)
        passed_val: Optional[bool] = None
        if has_passed_col and row["passed"] is not None:
            passed_val = bool(row["passed"])

        all_records.append(
            {
                "id": row["id"],
                "question_title": title,
                "company_name": str(row["company_name"] or "").strip() or "General",
                "language": str(row["language"] or "").strip() or "unknown",
                "difficulty": diff,
                "passed": passed_val,
                "score": _to_valid_score(row["score"]),
                "tests_passed": int(row["tests_passed"]) if row["tests_passed"] is not None else None,
                "total_tests": int(row["total_tests"]) if row["total_tests"] is not None else None,
                "date": local_date.isoformat() if local_date else None,
                "timestamp": _to_iso_timestamp(row["submitted_at"]),
                "_local_date": local_date,
                "_norm_title": title.lower(),
            }
        )

    filtered = [r for r in all_records if _in_date_range(r["_local_date"], start_date)]
    total_attempts = len(filtered) if start_date is not None else all_time_total

    attempted_by_title: Dict[str, str] = {}
    solved_titles: set[str] = set()
    passed_submissions = 0

    for rec in filtered:
        ntitle = rec["_norm_title"]
        attempted_by_title.setdefault(ntitle, rec["difficulty"])
        if rec["passed"] is True:
            passed_submissions += 1
            solved_titles.add(ntitle)

    diff_breakdown = {
        "Easy": {"attempted": 0, "solved": 0},
        "Medium": {"attempted": 0, "solved": 0},
        "Hard": {"attempted": 0, "solved": 0},
        "Unspecified": {"attempted": 0, "solved": 0},
    }
    for ntitle, diff in attempted_by_title.items():
        bucket = diff if diff in diff_breakdown else "Unspecified"
        diff_breakdown[bucket]["attempted"] += 1
        if ntitle in solved_titles:
            diff_breakdown[bucket]["solved"] += 1

    unique_attempted = len(attempted_by_title)
    solved_count = len(solved_titles) if has_passed_col else 0
    sample_count = len(filtered)

    success_rate = (
        round((passed_submissions / sample_count) * 100.0, 1)
        if has_passed_col and sample_count > 0
        else None
    )
    solved_problem_rate = (
        round((solved_count / unique_attempted) * 100.0, 1)
        if has_passed_col and unique_attempted > 0
        else None
    )

    history_clean = [
        {k: v for k, v in r.items() if not k.startswith("_")}
        for r in filtered[:limit]
    ]

    return (
        {
            "total_attempts": total_attempts,
            "all_time_total": all_time_total,
            "unique_attempted_problems": unique_attempted,
            "solved_count": solved_count,
            "passed_submissions": passed_submissions if has_passed_col else None,
            "success_rate": success_rate,
            "solved_problem_rate": solved_problem_rate,
            "has_reliable_solved_status": has_passed_col,
            "status_note": default_out["status_note"],
            "difficulty_breakdown": diff_breakdown,
            "difficulty_note": default_out["difficulty_note"],
            "history": history_clean,
            "available": True,
        },
        all_dates,
    )


def _collect_aptitude_section(
    conn: Any,
    student_id: str,
    tz_name: str,
    *,
    start_date: Optional[dt.date] = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
    use_service_summary: bool = True,
) -> Tuple[Dict[str, Any], List[dt.date]]:
    """Collect aptitude attempts, reusing `get_student_aptitude_summary` for weak-topic analytics."""
    default_out: Dict[str, Any] = {
        "total_attempts": 0,
        "all_time_total": 0,
        "average_score": None,
        "latest_score": None,
        "previous_score": None,
        "score_delta": None,
        "highest_score": None,
        "weak_topics": [],
        "history": [],
        "available": True,
    }
    cursor = conn.cursor()
    if not table_exists(cursor, "aptitude_attempts"):
        default_out["available"] = False
        return default_out, []

    cols = set(get_table_columns(cursor, "aptitude_attempts"))
    select_cols = [
        "id",
        "test_category" if "test_category" in cols else "'all' AS test_category",
        "total_questions" if "total_questions" in cols else "0 AS total_questions",
        "correct_count" if "correct_count" in cols else "0 AS correct_count",
        "score_percentage" if "score_percentage" in cols else "NULL AS score_percentage",
        "time_taken_seconds" if "time_taken_seconds" in cols else "NULL AS time_taken_seconds",
        "timed_out" if "timed_out" in cols else "0 AS timed_out",
        "weak_topics_json" if "weak_topics_json" in cols else "'[]' AS weak_topics_json",
        "created_at" if "created_at" in cols else "NULL AS created_at",
    ]
    cursor.execute(
        f"""
        SELECT {", ".join(select_cols)}
        FROM aptitude_attempts
        WHERE student_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (student_id, MAX_HISTORY_LIMIT),
    )
    rows = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) FROM aptitude_attempts WHERE student_id = ?", (student_id,))
    all_time_total = int(cursor.fetchone()[0] or 0)

    records: List[Dict[str, Any]] = []
    all_dates: List[dt.date] = []

    for row in rows:
        local_date = _to_local_date(row["created_at"], tz_name)
        if local_date is not None:
            all_dates.append(local_date)
        score = _to_valid_score(row["score_percentage"])
        records.append(
            {
                "id": row["id"],
                "test_category": str(row["test_category"] or "all"),
                "total_questions": int(row["total_questions"] or 0),
                "correct_count": int(row["correct_count"] or 0),
                "score_percentage": score,
                "time_taken_seconds": int(row["time_taken_seconds"]) if row["time_taken_seconds"] is not None else None,
                "timed_out": bool(row["timed_out"]),
                "date": local_date.isoformat() if local_date else None,
                "timestamp": _to_iso_timestamp(row["created_at"]),
                "_local_date": local_date,
            }
        )

    filtered = [r for r in records if _in_date_range(r["_local_date"], start_date)]
    chronological = list(reversed(filtered))
    valid_scores = [r["score_percentage"] for r in chronological if r["score_percentage"] is not None]

    avg_score = round(sum(valid_scores) / len(valid_scores), 1) if valid_scores else None
    latest_score = valid_scores[-1] if valid_scores else None
    previous_score = valid_scores[-2] if len(valid_scores) >= 2 else None
    score_delta = (
        round(latest_score - previous_score, 1)
        if latest_score is not None and previous_score is not None
        else None
    )
    highest_score = max(valid_scores) if valid_scores else None

    weak_topics: List[Dict[str, Any]] = []
    if use_service_summary and all_time_total > 0:
        try:
            summary = get_student_aptitude_summary(student_id)
            if summary.get("has_attempts"):
                weak_topics = list(summary.get("weak_topics") or [])[:5]
                if start_date is None and summary.get("average_score") is not None:
                    # Keep exact service average when unfiltered (bounded identically for <=20 attempts)
                    if all_time_total <= 20:
                        avg_score = _to_valid_score(summary.get("average_score"))
        except Exception as exc:
            logger.debug("Falling back from aptitude_service summary: %s", exc)

    if not weak_topics and rows:
        latest_weak = _safe_json_loads(rows[0]["weak_topics_json"], [])
        weak_topics = [t for t in latest_weak if isinstance(t, dict)][:5]

    history_clean = [
        {k: v for k, v in r.items() if k != "_local_date"}
        for r in chronological[-limit:]
    ]

    return (
        {
            "total_attempts": len(filtered) if start_date is not None else all_time_total,
            "all_time_total": all_time_total,
            "average_score": avg_score,
            "latest_score": latest_score,
            "previous_score": previous_score,
            "score_delta": score_delta,
            "highest_score": highest_score,
            "weak_topics": weak_topics,
            "weak_topic_threshold_pct": WEAK_TOPIC_THRESHOLD_PCT,
            "history": history_clean,
            "available": True,
        },
        all_dates,
    )


def _collect_gd_dates(conn: Any, student_id: str, tz_name: str) -> List[dt.date]:
    cursor = conn.cursor()
    if not table_exists(cursor, "gd_practice_attempts"):
        return []
    cursor.execute(
        """
        SELECT created_at
        FROM gd_practice_attempts
        WHERE student_id = ?
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (student_id, MAX_HISTORY_LIMIT),
    )
    dates: List[dt.date] = []
    for row in cursor.fetchall():
        d = _to_local_date(row["created_at"], tz_name)
        if d is not None:
            dates.append(d)
    return dates


def _fetch_resource_progress_counts(cursor: Any, student_id: str) -> Dict[str, int]:
    default = {"started": 0, "done": 0, "total_tracked": 0}
    if not table_exists(cursor, "student_learning_resource_progress"):
        return default
    try:
        cursor.execute(
            """
            SELECT status, COUNT(*) AS cnt
            FROM student_learning_resource_progress
            WHERE user_id = ?
            GROUP BY status
            """,
            (student_id,),
        )
        counts = {str(r["status"]).lower(): int(r["cnt"] or 0) for r in cursor.fetchall()}
        started = counts.get("started", 0)
        done = counts.get("done", 0)
        return {"started": started, "done": done, "total_tracked": started + done}
    except Exception as exc:
        logger.debug("Skipping student_learning_resource_progress: %s", exc)
        return default


def _fetch_roadmap_checkpoints_summary(cursor: Any, student_id: str, analysis_id: str) -> Dict[str, Any]:
    default: Dict[str, Any] = {"completed": 0, "passed": 0, "average_percentage": None}
    if not table_exists(cursor, "roadmap_week_checkpoints"):
        return default
    try:
        cursor.execute(
            """
            SELECT passed, percentage
            FROM roadmap_week_checkpoints
            WHERE student_id = ? AND analysis_id = ?
            """,
            (student_id, analysis_id),
        )
        cp_rows = cursor.fetchall()
        if not cp_rows:
            return default
        cp_scores = [
            s for r in cp_rows if (s := _to_valid_score(r["percentage"])) is not None
        ]
        return {
            "completed": len(cp_rows),
            "passed": sum(1 for r in cp_rows if r["passed"]),
            "average_percentage": round(sum(cp_scores) / len(cp_scores), 1) if cp_scores else None,
        }
    except Exception as exc:
        logger.debug("Skipping roadmap_week_checkpoints: %s", exc)
        return default


def _fetch_synced_roadmap_tasks(
    cursor: Any,
    student_id: str,
    analysis_id: str,
    company_name: str,
    all_tasks: Sequence[Dict[str, Any]],
) -> Tuple[set[str], List[Dict[str, Any]]]:
    completed_ids: set[str] = set()
    completed_events: List[Dict[str, Any]] = []
    if not table_exists(cursor, "roadmap_task_progress"):
        return completed_ids, completed_events
    try:
        cursor.execute(
            """
            SELECT task_id, completed, completed_at, updated_at
            FROM roadmap_task_progress
            WHERE student_id = ? AND analysis_id = ? AND completed = 1
            ORDER BY COALESCE(completed_at, updated_at) DESC
            LIMIT ?
            """,
            (student_id, analysis_id, MAX_SYNC_TASKS),
        )
        task_title_map = {t["task_id"]: t for t in all_tasks}
        for row in cursor.fetchall():
            tid = str(row["task_id"])
            completed_ids.add(tid)
            tmeta = task_title_map.get(tid)
            ts_iso = _to_iso_timestamp(row["completed_at"] or row["updated_at"])
            completed_events.append(
                {
                    "id": f"roadmap-{analysis_id}-{tid}",
                    "category": "roadmap",
                    "category_label": "Roadmap Task",
                    "icon": "fa-list-check",
                    "badge_class": "bg-success text-white",
                    "color": "#15803d",
                    "title": f"Completed Roadmap Task: {tmeta['title']}" if tmeta else f"Completed Roadmap Task ({tid})",
                    "description": (
                        f"{tmeta['week']} ({tmeta['category']}) — {company_name}"
                        if tmeta
                        else "Synced roadmap checklist task completed."
                    ),
                    "event_date": (ts_iso or "")[:10] if ts_iso else None,
                    "display_date": (ts_iso or "")[:10] if ts_iso else "Synced",
                    "timestamp": ts_iso or "",
                    "is_milestone": False,
                    "source": "roadmap_task_progress",
                }
            )
    except Exception as exc:
        logger.debug("Skipping roadmap_task_progress: %s", exc)
    return completed_ids, completed_events


def _collect_roadmap_section(
    conn: Any,
    student_id: str,
    latest_roadmap_row: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Compute roadmap completion from server-synced task progress plus optional checkpoints/resources."""
    cursor = conn.cursor()
    default_out: Dict[str, Any] = {
        "analysis_id": None,
        "company_name": None,
        "target_role": None,
        "total_tasks": 0,
        "completed_tasks": 0,
        "pending_tasks": 0,
        "completion_percentage": None,
        "sync_source": "no_roadmap",
        "sync_note": (
            "No personalized preparation roadmap found yet. Run a resume analysis to generate "
            "a 6-week roadmap."
        ),
        "week_breakdown": [],
        "outstanding_tasks": [],
        "checkpoints": {"completed": 0, "passed": 0, "average_percentage": None},
        "resources": _fetch_resource_progress_counts(cursor, student_id),
    }
    if not latest_roadmap_row:
        return default_out, []

    analysis_id = latest_roadmap_row["analysis_id"]
    company_name = latest_roadmap_row.get("company_name") or "Roadmap"
    weeks, all_tasks = _extract_roadmap_tasks(latest_roadmap_row.get("learning_roadmap"))
    total_tasks = len(all_tasks)
    default_out["analysis_id"] = analysis_id
    default_out["company_name"] = latest_roadmap_row.get("company_name")
    default_out["target_role"] = latest_roadmap_row.get("target_role")
    default_out["checkpoints"] = _fetch_roadmap_checkpoints_summary(cursor, student_id, analysis_id)

    completed_ids, completed_events = _fetch_synced_roadmap_tasks(
        cursor, student_id, analysis_id, company_name, all_tasks
    )

    completed_tasks = 0
    week_breakdown: List[Dict[str, Any]] = []
    outstanding: List[Dict[str, Any]] = []
    for week in weeks:
        w_tasks = week["tasks"]
        w_total = len(w_tasks)
        w_done = 0
        for task in w_tasks:
            if task["task_id"] in completed_ids:
                w_done += 1
            elif len(outstanding) < 12:
                outstanding.append(
                    {
                        "task_id": task["task_id"],
                        "week": week["week"],
                        "category": task["category"],
                        "title": task["title"],
                    }
                )
        completed_tasks += w_done
        week_breakdown.append(
            {
                "week": week["week"],
                "week_id": week["week_id"],
                "total_tasks": w_total,
                "completed_tasks": w_done,
                "pending_tasks": max(0, w_total - w_done),
                "completion_percentage": round((w_done / w_total) * 100.0, 1) if w_total > 0 else None,
                "estimated_hours": week.get("estimated_hours"),
            }
        )

    completion_pct = round((completed_tasks / total_tasks) * 100.0, 1) if total_tasks > 0 else None
    if total_tasks == 0:
        sync_source = "no_roadmap"
        sync_note = "This analysis roadmap does not contain checkable tasks yet."
    elif completed_tasks > 0:
        sync_source = "server_synced"
        sync_note = "Synced with your account roadmap checklist across devices."
    else:
        sync_source = "awaiting_browser_sync"
        sync_note = (
            "No server-synced completions yet. Existing browser checklist progress from your "
            "analysis dashboard is kept locally and can be synced here."
        )

    default_out.update(
        {
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "pending_tasks": max(0, total_tasks - completed_tasks),
            "completion_percentage": completion_pct,
            "sync_source": sync_source,
            "sync_note": sync_note,
            "week_breakdown": week_breakdown,
            "outstanding_tasks": outstanding,
        }
    )
    return default_out, completed_events


def _load_activity_log_dates(cursor: Any, student_id: str) -> set[dt.date]:
    extra: set[dt.date] = set()
    if not table_exists(cursor, "preparation_activity_log"):
        return extra
    try:
        cursor.execute(
            """
            SELECT DISTINCT activity_date
            FROM preparation_activity_log
            WHERE student_id = ?
            ORDER BY activity_date DESC
            LIMIT 365
            """,
            (student_id,),
        )
        for row in cursor.fetchall():
            try:
                extra.add(dt.date.fromisoformat(str(row["activity_date"])[:10]))
            except (ValueError, TypeError):
                continue
    except Exception as exc:
        logger.debug("Skipping preparation_activity_log for streak: %s", exc)
    return extra


def _compute_streak_runs(date_set: set[dt.date], today_local: dt.date) -> Tuple[int, int, Optional[str]]:
    if not date_set:
        return 0, 0, None
    sorted_dates = sorted(date_set)
    longest = 0
    run = 0
    prev_d: Optional[dt.date] = None
    for d in sorted_dates:
        run = run + 1 if (prev_d is not None and (d - prev_d).days == 1) else 1
        longest = max(longest, run)
        prev_d = d

    yesterday = today_local - dt.timedelta(days=1)
    anchor = today_local if today_local in date_set else (yesterday if yesterday in date_set else None)
    current = 0
    while anchor is not None and anchor in date_set:
        current += 1
        anchor -= dt.timedelta(days=1)
    return current, longest, sorted_dates[-1].isoformat()


def _collect_streak_info(
    conn: Any,
    student_id: str,
    today_local: dt.date,
    activity_dates: Sequence[dt.date],
) -> Dict[str, Any]:
    """Read-only streak and active-day computation using `student_streaks` or derived dates."""
    cursor = conn.cursor()
    date_set = set(activity_dates) | _load_activity_log_dates(cursor, student_id)
    current_streak, longest_streak, last_activity_date = _compute_streak_runs(date_set, today_local)
    total_active_days = len(date_set)

    if table_exists(cursor, "student_streaks"):
        try:
            cursor.execute(
                """
                SELECT current_streak, longest_streak, last_activity_date, total_active_days
                FROM student_streaks
                WHERE student_id = ?
                """,
                (student_id,),
            )
            srow = cursor.fetchone()
            if srow:
                longest_streak = max(longest_streak, int(srow["longest_streak"] or 0))
                total_active_days = max(total_active_days, int(srow["total_active_days"] or 0))
                if not last_activity_date and srow["last_activity_date"]:
                    last_activity_date = str(srow["last_activity_date"])[:10]
        except Exception as exc:
            logger.debug("Skipping student_streaks lookup: %s", exc)

    return {
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "total_active_days": total_active_days,
        "last_activity_date": last_activity_date,
        "active_today": today_local in date_set,
    }


# ==============================================================================
# Weekly Summary & Comparison (No Double-Counting)
# ==============================================================================


def _resolve_week_windows(
    today_local: dt.date,
    week_period: str,
) -> Tuple[dt.date, dt.date, dt.date, dt.date]:
    """Return `(cur_start, cur_end, prev_start, prev_end)` inclusive local date windows."""
    if week_period == "current_week":
        cur_start = today_local - dt.timedelta(days=today_local.weekday())
        cur_end = cur_start + dt.timedelta(days=6)
    elif week_period == "previous_week":
        this_monday = today_local - dt.timedelta(days=today_local.weekday())
        cur_end = this_monday - dt.timedelta(days=1)
        cur_start = cur_end - dt.timedelta(days=6)
    else:
        cur_end = today_local
        cur_start = today_local - dt.timedelta(days=6)

    prev_end = cur_start - dt.timedelta(days=1)
    prev_start = prev_end - dt.timedelta(days=6)
    return cur_start, cur_end, prev_start, prev_end


def _build_weekly_summary(
    *,
    resume_dates: Sequence[dt.date],
    interview_dates: Sequence[dt.date],
    coding_dates: Sequence[dt.date],
    aptitude_dates: Sequence[dt.date],
    gd_dates: Sequence[dt.date],
    today_local: dt.date,
    week_period: str,
    tz_name: str,
) -> Dict[str, Any]:
    """Group genuine activity dates into exact local-day windows without double-counting."""
    cur_start, cur_end, prev_start, prev_end = _resolve_week_windows(today_local, week_period)

    days_map: Dict[dt.date, Dict[str, Any]] = {}
    for offset in range(7):
        day = cur_start + dt.timedelta(days=offset)
        days_map[day] = {
            "date": day.isoformat(),
            "label": day.strftime("%a %d %b"),
            "day_name": day.strftime("%a"),
            "total": 0,
            "resume_analyses": 0,
            "completed_interviews": 0,
            "coding_submissions": 0,
            "aptitude_attempts": 0,
            "gd_attempts": 0,
        }

    breakdown = {
        "resume_analyses": 0,
        "completed_interviews": 0,
        "coding_submissions": 0,
        "aptitude_attempts": 0,
        "gd_attempts": 0,
    }
    previous_week_total = 0

    def _accumulate(dates: Sequence[dt.date], key: str) -> None:
        nonlocal previous_week_total
        for d in dates:
            if cur_start <= d <= cur_end:
                days_map[d][key] += 1
                days_map[d]["total"] += 1
                breakdown[key] += 1
            elif prev_start <= d <= prev_end:
                previous_week_total += 1

    _accumulate(resume_dates, "resume_analyses")
    _accumulate(interview_dates, "completed_interviews")
    _accumulate(coding_dates, "coding_submissions")
    _accumulate(aptitude_dates, "aptitude_attempts")
    _accumulate(gd_dates, "gd_attempts")

    daily_breakdown = [days_map[cur_start + dt.timedelta(days=i)] for i in range(7)]
    total_activities = sum(breakdown.values())
    active_days = sum(1 for item in daily_breakdown if item["total"] > 0)
    consistency_pct = round((active_days / 7.0) * 100.0, 1)

    most_active_day: Optional[Dict[str, Any]] = None
    if total_activities > 0:
        top = max(daily_breakdown, key=lambda item: (item["total"], item["date"]))
        most_active_day = {
            "date": top["date"],
            "label": top["label"],
            "day_name": top["day_name"],
            "count": top["total"],
        }

    change_pct: Optional[float] = None
    if previous_week_total > 0:
        change_pct = round(((total_activities - previous_week_total) / previous_week_total) * 100.0, 1)

    return {
        "period": week_period,
        "timezone": tz_name,
        "start_date": cur_start.isoformat(),
        "end_date": cur_end.isoformat(),
        "previous_start_date": prev_start.isoformat(),
        "previous_end_date": prev_end.isoformat(),
        "total_activities": total_activities,
        "breakdown": breakdown,
        "daily_breakdown": daily_breakdown,
        "most_active_day": most_active_day,
        "active_days_count": active_days,
        "consistency_percentage": consistency_pct,
        "previous_week_total": previous_week_total,
        "change_percentage": change_pct,
    }


# ==============================================================================
# Overall Readiness & Deterministic Insights
# ==============================================================================


def _compute_overall_readiness(
    *,
    resume: Dict[str, Any],
    interviews: Dict[str, Any],
    coding: Dict[str, Any],
    aptitude: Dict[str, Any],
    streak: Dict[str, Any],
    total_activities: int,
) -> Dict[str, Any]:
    """Compute normalized weighted readiness across only dimensions with valid numeric data."""
    raw_scores: Dict[str, Optional[float]] = {
        "resume": resume.get("latest_ats_score"),
        "interviews": interviews.get("average_score") if interviews.get("completed_sessions", 0) > 0 else None,
        "coding": coding.get("success_rate") if coding.get("has_reliable_solved_status") else None,
        "aptitude": aptitude.get("average_score") if aptitude.get("total_attempts", 0) > 0 else None,
    }

    available_weight_sum = sum(
        READINESS_WEIGHTS[k] for k, v in raw_scores.items() if v is not None
    )
    dimensions: List[Dict[str, Any]] = []
    weighted_total = 0.0
    available_count = 0

    for key, base_weight in READINESS_WEIGHTS.items():
        score = raw_scores[key]
        is_avail = score is not None
        norm_weight = round(base_weight / available_weight_sum, 4) if (is_avail and available_weight_sum > 0) else 0.0
        if is_avail and score is not None:
            weighted_total += score * norm_weight
            available_count += 1
        dimensions.append(
            {
                "key": key,
                "label": READINESS_LABELS[key],
                "base_weight": base_weight,
                "normalized_weight": norm_weight,
                "score": score,
                "available": is_avail,
            }
        )

    readiness_score = round(weighted_total, 1) if available_count > 0 else None
    has_sufficient_data = available_count >= 2

    if available_count == 0:
        status_label = "No assessment data yet"
    elif available_count == 1:
        status_label = "Preliminary (1 of 4 dimensions)"
    elif available_count < 4:
        status_label = f"Partial ({available_count} of 4 dimensions)"
    else:
        status_label = "All 4 dimensions assessed"

    return {
        "readiness_score": readiness_score,
        "has_sufficient_data": has_sufficient_data,
        "dimensions_available": available_count,
        "total_dimensions": len(READINESS_WEIGHTS),
        "status_label": status_label,
        "dimensions": dimensions,
        "total_activities": total_activities,
        "completed_mock_interviews": interviews.get("completed_sessions", 0),
        "resume_analyses_completed": resume.get("total_analyses", 0),
        "coding_problems_solved": coding.get("solved_count", 0),
        "aptitude_attempts": aptitude.get("total_attempts", 0),
        "current_streak": streak.get("current_streak", 0),
        "longest_streak": streak.get("longest_streak", 0),
        "total_active_days": streak.get("total_active_days", 0),
        "last_activity_date": streak.get("last_activity_date"),
        "disclaimer": DISCLAIMER_TEXT,
    }


def _insight(
    insight_id: str,
    category: str,
    severity: str,
    title: str,
    message: str,
    source: str,
    metric_ref: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "id": insight_id,
        "category": category,
        "severity": severity,
        "title": title,
        "message": message,
        "source": source,
        "metric_ref": metric_ref,
    }


def _score_trend_insight(
    *,
    category: str,
    source: str,
    delta: Optional[float],
    latest: Optional[float],
    previous: Optional[float],
    up_title: str,
    down_title: str,
    noun: str,
) -> Optional[Dict[str, Any]]:
    if delta is None or delta == 0:
        return None
    if delta > 0:
        return _insight(
            f"{category}_improved",
            category,
            "positive",
            up_title,
            f"Your latest {noun} ({latest}/100) rose from {previous}/100 in the prior record.",
            source,
            {"latest": latest, "previous": previous},
        )
    return _insight(
        f"{category}_declined",
        category,
        "attention",
        down_title,
        f"Your latest {noun} ({latest}/100) is lower than the prior record ({previous}/100).",
        source,
        {"latest": latest, "previous": previous},
    )


def _weekly_activity_insight(weekly: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    wk_total = weekly.get("total_activities", 0)
    wk_prev = weekly.get("previous_week_total", 0)
    if wk_total == 0:
        return _insight(
            "weekly_inactive",
            "weekly",
            "warning",
            "No preparation activity in this window",
            (
                f"No activities were recorded between {weekly['start_date']} and {weekly['end_date']}. "
                "A short coding or aptitude session today keeps momentum going."
            ),
            "weekly",
            {"total_activities": 0, "previous_week_total": wk_prev},
        )
    chg = weekly.get("change_percentage")
    if wk_prev <= 0 or chg is None or chg == 0:
        return None
    if chg > 0:
        return _insight(
            "weekly_up",
            "weekly",
            "positive",
            f"Weekly activity up {chg}%",
            (
                f"You logged {wk_total} activities ({weekly['start_date']} to {weekly['end_date']}), "
                f"up from {wk_prev} in the previous 7-day window."
            ),
            "weekly",
            {"total": wk_total, "previous": wk_prev, "change_percentage": chg},
        )
    return _insight(
        "weekly_down",
        "weekly",
        "info",
        f"Weekly activity down {abs(chg)}%",
        f"You logged {wk_total} activities compared with {wk_prev} in the prior 7-day window.",
        "weekly",
        {"total": wk_total, "previous": wk_prev, "change_percentage": chg},
    )


def _dimension_comparison_insights(overall: Dict[str, Any]) -> List[Dict[str, Any]]:
    assessed = [d for d in overall.get("dimensions", []) if d["available"] and d["score"] is not None]
    if len(assessed) < 2:
        return []
    strongest = max(assessed, key=lambda d: d["score"])
    weakest = min(assessed, key=lambda d: d["score"])
    out = [
        _insight(
            "strongest_dimension",
            strongest["key"],
            "positive",
            f"Strongest area: {strongest['label'].split(' (')[0]}",
            f"Scored {strongest['score']}/100 across your recorded assessments, currently your highest area.",
            strongest["key"],
            {"dimension": strongest["key"], "score": strongest["score"]},
        )
    ]
    if weakest["key"] != strongest["key"] and weakest["score"] < strongest["score"]:
        out.append(
            _insight(
                "weakest_dimension",
                weakest["key"],
                "attention",
                f"Top improvement area: {weakest['label'].split(' (')[0]}",
                (
                    f"Currently at {weakest['score']}/100 based on recorded data — "
                    "improving this area offers the largest lift to your overall readiness."
                ),
                weakest["key"],
                {"dimension": weakest["key"], "score": weakest["score"]},
            )
        )
    return out


def _generate_deterministic_insights(
    *,
    overall: Dict[str, Any],
    resume: Dict[str, Any],
    interviews: Dict[str, Any],
    coding: Dict[str, Any],
    aptitude: Dict[str, Any],
    roadmap: Dict[str, Any],
    weekly: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Produce deterministic, record-traceable insights without inventing data."""
    if overall["total_activities"] == 0 and overall["dimensions_available"] == 0:
        return [
            _insight(
                "no_activity_yet",
                "overview",
                "info",
                "Start tracking your placement preparation",
                (
                    "No preparation records exist for your account yet. Upload a resume, "
                    "take an aptitude quiz, or solve a coding problem to unlock trend insights."
                ),
                "overall",
            )
        ]

    insights: List[Dict[str, Any]] = []
    resume_item = _score_trend_insight(
        category="resume",
        source="analyses",
        delta=resume.get("ats_score_delta"),
        latest=resume.get("latest_ats_score"),
        previous=resume.get("previous_ats_score"),
        up_title=f"Resume ATS score improved (+{resume.get('ats_score_delta')})",
        down_title=f"Resume ATS score dropped ({resume.get('ats_score_delta')})",
        noun="ATS score",
    )
    if resume_item:
        insights.append(resume_item)

    int_item = _score_trend_insight(
        category="interviews",
        source="interviews",
        delta=interviews.get("score_delta"),
        latest=interviews.get("latest_score"),
        previous=interviews.get("previous_score"),
        up_title=f"Mock interview score improved (+{interviews.get('score_delta')})",
        down_title=f"Mock interview score dipped ({interviews.get('score_delta')})",
        noun="completed mock interview score",
    )
    if int_item:
        insights.append(int_item)

    if coding.get("total_attempts", 0) > 0 and coding.get("success_rate") is not None and coding["success_rate"] < 60:
        insights.append(
            _insight(
                "coding_needs_practice",
                "coding",
                "attention",
                "Coding pass rate needs attention",
                (
                    f"{coding['passed_submissions']} of {coding['total_attempts']} recorded submissions "
                    f"passed ({coding['success_rate']}%). Practice Easy/Medium problems to build consistency."
                ),
                "coding_submissions",
                {"success_rate": coding["success_rate"], "solved_count": coding["solved_count"]},
            )
        )

    apt_delta = aptitude.get("score_delta")
    if apt_delta is not None and apt_delta < 0:
        insights.append(
            _insight(
                "aptitude_declining",
                "aptitude",
                "attention",
                f"Aptitude score declined ({apt_delta}%)",
                (
                    f"Your latest aptitude score ({aptitude['latest_score']}%) dropped from "
                    f"{aptitude['previous_score']}%. Review weak topics before your next test."
                ),
                "aptitude_attempts",
                {"latest": aptitude["latest_score"], "previous": aptitude["previous_score"]},
            )
        )
    elif aptitude.get("weak_topics"):
        top_weak = aptitude["weak_topics"][0]
        weak_acc = top_weak.get("accuracy_percentage")
        if weak_acc is not None:
            weak_name = top_weak.get("topic") or "Quantitative topics"
            insights.append(
                _insight(
                    "aptitude_weak_topic",
                    "aptitude",
                    "attention",
                    f"Focus on {weak_name}",
                    (
                        f"Recorded aptitude accuracy in {weak_name} is {weak_acc}%, "
                        f"below the {WEAK_TOPIC_THRESHOLD_PCT:.0f}% target threshold."
                    ),
                    "aptitude_attempts",
                    {"topic": weak_name, "accuracy": weak_acc},
                )
            )

    weekly_item = _weekly_activity_insight(weekly)
    if weekly_item:
        insights.append(weekly_item)

    insights.extend(_dimension_comparison_insights(overall))

    if roadmap.get("total_tasks", 0) > 0 and roadmap.get("completed_tasks", 0) > 0:
        pct = roadmap["completion_percentage"]
        insights.append(
            _insight(
                "roadmap_progress",
                "roadmap",
                "positive" if (pct or 0) >= 50 else "info",
                f"Roadmap {pct}% complete",
                (
                    f"Completed {roadmap['completed_tasks']} of {roadmap['total_tasks']} "
                    f"synced tasks ({roadmap['pending_tasks']} pending)."
                ),
                "roadmap_task_progress",
                {"completed": roadmap["completed_tasks"], "total": roadmap["total_tasks"]},
            )
        )

    return insights


# ==============================================================================
# Demo Mode Payload (Strictly Synthetic — Never Queries Real Student Data)
# ==============================================================================


def build_demo_placement_progress(
    *,
    week_period: str = "last_7_days",
    date_range: str = "all",
    timeline_category: Optional[str] = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> Dict[str, Any]:
    """Return a clearly labeled demo preview derived strictly from synthetic sample data."""
    sample = get_synthetic_sample_analysis()
    results = sample.get("results") or {}
    ats_score = _extract_ats_score_from_results(results)
    match_pct = _extract_match_score_from_results(results)
    weeks, all_tasks = _extract_roadmap_tasks(results.get("learning_roadmap"))
    today_local = reference_date_for_timezone(utc_now(), "UTC")
    cur_start, cur_end, prev_start, prev_end = _resolve_week_windows(today_local, week_period)

    resume = {
        "total_analyses": 1,
        "all_time_total": 1,
        "latest_ats_score": ats_score,
        "previous_ats_score": None,
        "ats_score_delta": None,
        "highest_ats_score": ats_score,
        "latest_match_percentage": match_pct,
        "history": [
            {
                "analysis_id": sample["id"],
                "version_number": 1,
                "date": str(sample.get("created_at") or "")[:10] or None,
                "timestamp": _to_iso_timestamp(sample.get("created_at")),
                "ats_score": ats_score,
                "match_percentage": match_pct,
                "company_name": sample.get("company_name"),
                "target_role": "Software Engineer",
                "resume_filename": sample.get("resume_filename"),
                "delta_from_previous": None,
            }
        ],
        "available": True,
    }
    interviews = {
        "total_sessions": 0,
        "all_time_total": 0,
        "completed_sessions": 0,
        "in_progress_sessions": 0,
        "average_score": None,
        "latest_score": None,
        "previous_score": None,
        "score_delta": None,
        "highest_score": None,
        "history": [],
        "available": True,
    }
    coding = {
        "total_attempts": 0,
        "all_time_total": 0,
        "unique_attempted_problems": 0,
        "solved_count": 0,
        "passed_submissions": 0,
        "success_rate": None,
        "solved_problem_rate": None,
        "has_reliable_solved_status": True,
        "status_note": "Demo mode does not fabricate coding submissions.",
        "difficulty_breakdown": {
            "Easy": {"attempted": 0, "solved": 0},
            "Medium": {"attempted": 0, "solved": 0},
            "Hard": {"attempted": 0, "solved": 0},
            "Unspecified": {"attempted": 0, "solved": 0},
        },
        "difficulty_note": "Sign in and submit solutions to track your coding progress.",
        "history": [],
        "available": True,
    }
    aptitude = {
        "total_attempts": 0,
        "all_time_total": 0,
        "average_score": None,
        "latest_score": None,
        "previous_score": None,
        "score_delta": None,
        "highest_score": None,
        "weak_topics": [],
        "weak_topic_threshold_pct": WEAK_TOPIC_THRESHOLD_PCT,
        "history": [],
        "available": True,
    }
    roadmap = {
        "analysis_id": sample["id"],
        "company_name": sample.get("company_name"),
        "target_role": "Software Engineer",
        "total_tasks": len(all_tasks),
        "completed_tasks": 0,
        "pending_tasks": len(all_tasks),
        "completion_percentage": 0.0 if all_tasks else None,
        "sync_source": "demo",
        "sync_note": "Demo preview uses a synthetic sample roadmap; sign in to sync real progress.",
        "week_breakdown": [
            {
                "week": w["week"],
                "week_id": w["week_id"],
                "total_tasks": len(w["tasks"]),
                "completed_tasks": 0,
                "pending_tasks": len(w["tasks"]),
                "completion_percentage": 0.0 if w["tasks"] else None,
                "estimated_hours": w.get("estimated_hours"),
            }
            for w in weeks
        ],
        "outstanding_tasks": [
            {
                "task_id": t["task_id"],
                "week": t["week"],
                "category": t["category"],
                "title": t["title"],
            }
            for t in all_tasks[:12]
        ],
        "checkpoints": {"completed": 0, "passed": 0, "average_percentage": None},
        "resources": {"started": 0, "done": 0, "total_tracked": 0},
    }
    weekly = {
        "period": week_period,
        "timezone": "UTC",
        "start_date": cur_start.isoformat(),
        "end_date": cur_end.isoformat(),
        "previous_start_date": prev_start.isoformat(),
        "previous_end_date": prev_end.isoformat(),
        "total_activities": 0,
        "breakdown": {
            "resume_analyses": 0,
            "completed_interviews": 0,
            "coding_submissions": 0,
            "aptitude_attempts": 0,
            "gd_attempts": 0,
        },
        "daily_breakdown": [
            {
                "date": (cur_start + dt.timedelta(days=i)).isoformat(),
                "label": (cur_start + dt.timedelta(days=i)).strftime("%a %d %b"),
                "day_name": (cur_start + dt.timedelta(days=i)).strftime("%a"),
                "total": 0,
                "resume_analyses": 0,
                "completed_interviews": 0,
                "coding_submissions": 0,
                "aptitude_attempts": 0,
                "gd_attempts": 0,
            }
            for i in range(7)
        ],
        "most_active_day": None,
        "active_days_count": 0,
        "consistency_percentage": 0.0,
        "previous_week_total": 0,
        "change_percentage": None,
    }
    streak = {
        "current_streak": 0,
        "longest_streak": 0,
        "total_active_days": 0,
        "last_activity_date": str(sample.get("created_at") or "")[:10] or None,
        "active_today": False,
    }
    overall = _compute_overall_readiness(
        resume=resume,
        interviews=interviews,
        coding=coding,
        aptitude=aptitude,
        streak=streak,
        total_activities=1,
    )
    insights = [
        {
            "id": "demo_notice",
            "category": "overview",
            "severity": "info",
            "title": "Demo Mode Preview",
            "message": (
                "Showing the synthetic sample resume analysis only. No real student records "
                "are loaded, and no interview, coding, or aptitude scores are fabricated."
            ),
            "source": "demo",
            "metric_ref": None,
        }
    ]
    sample_event = {
        "id": f"demo-resume-{sample['id']}",
        "category": "resume_revisions",
        "category_label": "Resume Revisions",
        "icon": "fa-file-lines",
        "badge_class": "bg-primary text-white",
        "color": "#2563eb",
        "title": "Sample Resume Analysis (Google)",
        "description": f"Synthetic demo resume evaluation with ATS Score {ats_score}/100.",
        "event_date": str(sample.get("created_at") or "")[:10],
        "display_date": str(sample.get("created_at") or "")[:10],
        "timestamp": _to_iso_timestamp(sample.get("created_at")) or "",
        "is_milestone": False,
        "source": "demo",
    }
    activities = (
        [sample_event]
        if (not timeline_category or timeline_category.lower() in ("all", "resume", "resume_revisions"))
        else []
    )[:limit]

    return {
        "is_demo": True,
        "demo_notice": "Demo mode displays synthetic sample data only. Real student records are isolated.",
        "date_range": date_range,
        "week_period": week_period,
        "timezone": "UTC",
        "overall": overall,
        "resume": resume,
        "interviews": interviews,
        "coding": coding,
        "aptitude": aptitude,
        "roadmap": roadmap,
        "weekly": weekly,
        "streak": streak,
        "insights": insights,
        "recent_activities": activities,
        "timeline_categories": [
            {"key": "all", "label": "All"},
            {"key": "resume_revisions", "label": "Resume"},
            {"key": "interviews", "label": "Interviews"},
            {"key": "practice_sessions", "label": "Coding & Aptitude"},
            {"key": "roadmap", "label": "Roadmap"},
            {"key": "applications", "label": "Applications"},
            {"key": "achievements", "label": "Milestones"},
        ],
    }


# ==============================================================================
# Primary Public Aggregator & Roadmap Sync
# ==============================================================================


def build_placement_progress(
    student_id: str,
    date_range: Optional[str] = None,
    *,
    week_period: str = "last_7_days",
    timeline_category: Optional[str] = None,
    limit: int = DEFAULT_HISTORY_LIMIT,
    offset: int = 0,
    timezone_name: Optional[str] = None,
    browser_timezone: Optional[str] = None,
    db_path: Optional[str] = None,
    is_demo: bool = False,
) -> Dict[str, Any]:
    """
    Aggregate genuine, student-scoped placement preparation metrics across all modules.
    Strictly read-only (never creates tables or modifies records on read).
    """
    norm_range = _normalize_date_range(date_range)
    norm_week = _normalize_week_period(week_period)
    eff_limit = _clamp_limit(limit)
    eff_offset = _clamp_offset(offset)
    sid = str(student_id or "").strip()

    if is_demo or sid == "demo_visitor":
        return build_demo_placement_progress(
            week_period=norm_week,
            date_range=norm_range,
            timeline_category=timeline_category,
            limit=eff_limit,
        )

    if not sid:
        raise ValueError("Authenticated student_id is required.")

    tz_name = _resolve_user_tz(
        sid,
        timezone_override=timezone_name,
        browser_timezone=browser_timezone,
        db_path=db_path,
    )
    today_local = reference_date_for_timezone(utc_now(), tz_name)
    start_date = _resolve_range_start_date(norm_range, today_local)

    with get_connection(db_path) as conn:
        resume, resume_dates, latest_roadmap_row = _collect_resume_section(
            conn, sid, tz_name, start_date=start_date, limit=eff_limit
        )
        interviews, interview_dates = _collect_interviews_section(
            conn, sid, tz_name, start_date=start_date, limit=eff_limit
        )
        coding, coding_dates = _collect_coding_section(
            conn, sid, tz_name, start_date=start_date, limit=eff_limit
        )
        aptitude, aptitude_dates = _collect_aptitude_section(
            conn,
            sid,
            tz_name,
            start_date=start_date,
            limit=eff_limit,
            use_service_summary=(db_path is None),
        )
        gd_dates = _collect_gd_dates(conn, sid, tz_name)
        roadmap, roadmap_events = _collect_roadmap_section(conn, sid, latest_roadmap_row)

        all_activity_dates = resume_dates + interview_dates + coding_dates + aptitude_dates + gd_dates
        streak = _collect_streak_info(conn, sid, today_local, all_activity_dates)

        # Reuse readiness_timeline_service in strict read-only mode (no CREATE TABLE)
        timeline_items: List[Dict[str, Any]] = []
        norm_cat = (timeline_category or "all").strip().lower()
        try:
            tl_filter = None if norm_cat in ("all", "roadmap", "") else norm_cat
            if norm_cat == "roadmap":
                timeline_items = []
            else:
                tl_res = get_placement_activity_timeline(
                    student_id=sid,
                    category=tl_filter,
                    limit=eff_limit + eff_offset,
                    offset=0,
                    start_date=start_date.isoformat() if start_date else None,
                    conn=conn,
                    ensure_table=False,
                )
                timeline_items = list(tl_res.get("items") or [])
        except Exception as exc:
            logger.warning("Readiness timeline unavailable for %s: %s", sid, exc)
            timeline_items = []

    if norm_cat in ("all", "roadmap", ""):
        timeline_items.extend(roadmap_events)

    timeline_items.sort(
        key=lambda item: (str(item.get("event_date") or ""), str(item.get("timestamp") or "")),
        reverse=True,
    )
    if start_date is not None:
        cutoff = start_date.isoformat()
        timeline_items = [
            it for it in timeline_items if (it.get("event_date") or "") >= cutoff
        ]
    recent_activities = timeline_items[eff_offset: eff_offset + eff_limit]

    weekly = _build_weekly_summary(
        resume_dates=resume_dates,
        interview_dates=interview_dates,
        coding_dates=coding_dates,
        aptitude_dates=aptitude_dates,
        gd_dates=gd_dates,
        today_local=today_local,
        week_period=norm_week,
        tz_name=tz_name,
    )

    total_activities = (
        resume.get("all_time_total", 0)
        + interviews.get("all_time_total", 0)
        + coding.get("all_time_total", 0)
        + aptitude.get("all_time_total", 0)
        + len(gd_dates)
    )
    if start_date is not None:
        total_activities = (
            resume.get("total_analyses", 0)
            + interviews.get("total_sessions", 0)
            + coding.get("total_attempts", 0)
            + aptitude.get("total_attempts", 0)
            + sum(1 for d in gd_dates if _in_date_range(d, start_date))
        )

    overall = _compute_overall_readiness(
        resume=resume,
        interviews=interviews,
        coding=coding,
        aptitude=aptitude,
        streak=streak,
        total_activities=total_activities,
    )
    insights = _generate_deterministic_insights(
        overall=overall,
        resume=resume,
        interviews=interviews,
        coding=coding,
        aptitude=aptitude,
        roadmap=roadmap,
        weekly=weekly,
    )

    return {
        "is_demo": False,
        "date_range": norm_range,
        "week_period": norm_week,
        "timezone": tz_name,
        "overall": overall,
        "resume": resume,
        "interviews": interviews,
        "coding": coding,
        "aptitude": aptitude,
        "roadmap": roadmap,
        "weekly": weekly,
        "streak": streak,
        "insights": insights,
        "recent_activities": recent_activities,
        "timeline_categories": [
            {"key": "all", "label": "All"},
            {"key": "resume_revisions", "label": "Resume"},
            {"key": "interviews", "label": "Interviews"},
            {"key": "practice_sessions", "label": "Coding & Aptitude"},
            {"key": "roadmap", "label": "Roadmap"},
            {"key": "applications", "label": "Applications"},
            {"key": "achievements", "label": "Milestones"},
        ],
    }


def sync_roadmap_task_progress(
    student_id: str,
    analysis_id: str,
    completed_task_ids: Sequence[str],
    *,
    replace: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Persist roadmap checklist completions for an analysis owned strictly by `student_id`.
    Raises `LookupError` when the analysis does not exist for this student.
    """
    sid = str(student_id or "").strip()
    aid = str(analysis_id or "").strip()
    if not sid or sid == "demo_visitor":
        raise PermissionError("Authentication is required to sync roadmap progress.")
    if not aid:
        raise ValueError("analysis_id is required.")

    raw_ids = list(completed_task_ids or [])
    if len(raw_ids) > MAX_SYNC_TASKS:
        raise ValueError(f"At most {MAX_SYNC_TASKS} roadmap task IDs may be synced at once.")

    cleaned_ids: List[str] = []
    seen: set[str] = set()
    for item in raw_ids:
        tid = str(item or "").strip()
        if not tid or not _TASK_ID_RE.match(tid):
            continue
        if tid not in seen:
            seen.add(tid)
            cleaned_ids.append(tid)

    now_iso = utc_now().isoformat()

    with transaction(db_path) as cursor:
        if not table_exists(cursor, "analyses"):
            raise LookupError("Analyses table is not available.")
        cursor.execute(
            "SELECT id, results_json FROM analyses WHERE id = ? AND student_id = ?",
            (aid, sid),
        )
        row = cursor.fetchone()
        if not row:
            raise LookupError("Analysis not found for this account.")

        if not table_exists(cursor, "roadmap_task_progress"):
            raise RuntimeError(
                "Roadmap persistence table is missing. Run database migrations first."
            )

        results = _safe_json_loads(row["results_json"], {})
        _, valid_tasks = _extract_roadmap_tasks(results.get("learning_roadmap"))
        valid_id_set = {t["task_id"] for t in valid_tasks}
        accepted_ids = (
            [tid for tid in cleaned_ids if tid in valid_id_set]
            if valid_id_set
            else cleaned_ids
        )

        if replace:
            cursor.execute(
                "DELETE FROM roadmap_task_progress WHERE student_id = ? AND analysis_id = ?",
                (sid, aid),
            )

        for tid in accepted_ids:
            cursor.execute(
                """
                INSERT INTO roadmap_task_progress (
                    id, student_id, analysis_id, task_id, completed, completed_at, updated_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT (student_id, analysis_id, task_id) DO UPDATE SET
                    completed = 1,
                    completed_at = COALESCE(roadmap_task_progress.completed_at, excluded.completed_at),
                    updated_at = excluded.updated_at
                """,
                (str(uuid.uuid4()), sid, aid, tid, now_iso, now_iso),
            )

        cursor.execute(
            """
            SELECT task_id
            FROM roadmap_task_progress
            WHERE student_id = ? AND analysis_id = ? AND completed = 1
            ORDER BY task_id ASC
            """,
            (sid, aid),
        )
        stored_ids = [str(r["task_id"]) for r in cursor.fetchall()]

    total_tasks = len(valid_tasks)
    completed_count = sum(1 for tid in stored_ids if (not valid_id_set or tid in valid_id_set))
    return {
        "analysis_id": aid,
        "synced_count": len(accepted_ids),
        "completed_task_ids": stored_ids,
        "total_tasks": total_tasks,
        "completed_tasks": completed_count,
        "pending_tasks": max(0, total_tasks - completed_count),
        "completion_percentage": round((completed_count / total_tasks) * 100.0, 1) if total_tasks > 0 else None,
    }


__all__ = [
    "DISCLAIMER_TEXT",
    "READINESS_LABELS",
    "READINESS_WEIGHTS",
    "VALID_DATE_RANGES",
    "VALID_WEEK_PERIODS",
    "build_demo_placement_progress",
    "build_placement_progress",
    "sync_roadmap_task_progress",
]
