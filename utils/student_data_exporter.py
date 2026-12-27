"""
Student Personal Data Download & Export Package Service (#258, #469, #1811)
========================================================================
Generates a comprehensive, portable personal data package for signed-in student
users in compliance with privacy and data portability expectations.

What is Included in the Data Package:
1. Student Profile & Account Metadata
2. Complete Resume Placement Analysis History & Saved Results
3. Job Application Records
4. Saved Interview Preparation Notes & Bookmarks
5. Mock Interview Performance History & Evaluated Transcripts
6. Saved Practice & Comparison Results (batch comparisons, coding, aptitude, GD)
7. Calendar Preparation Events & Analysis Annotations

Strict Security Guarantees:
- Passwords, password hashes, reset/verification tokens, 2FA secrets/backup codes,
  API keys, and session secrets are EXCLUDED.
- Multi-Tenant Isolation: Only the signed-in student's own records are exported.
- Large exports stream incrementally from SQLite via bounded cursor batches
  without buffering giant payloads or writing temporary files to disk.
"""

import io
import json
import logging
import sqlite3
import zipfile
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Generator, Iterable, List, Optional, Tuple

from db.connection import get_connection as get_db_connection
from utils.sql_safety import build_pragma_table_info_sql, build_select_sql

logger = logging.getLogger(__name__)

_EXPORT_TABLE_ALLOWLIST = frozenset(
    {
        "users",
        "student_profiles",
        "analyses",
        "job_applications",
        "interview_preparation_notes",
        "interviews",
        "bookmarked_coding_questions",
        "bookmarked_interview_questions",
        "analysis_annotations",
        "preparation_calendar_events",
        "batch_comparisons",
        "coding_submissions",
        "aptitude_attempts",
        "gd_practice_attempts",
        "student_courses",
        "hackathon_achievements",
        "post_interview_journal_entries",
        "student_answer_blocks",
    }
)

_SECRET_KEY_SUBSTRINGS = (
    "password",
    "token",
    "secret",
    "salt",
    "hash",
    "credential",
    "api_key",
    "apikey",
    "private_key",
    "auth_session",
    "session_id",
    "two_factor",
    "backup_code",
    "authorization",
)


def _sanitize_record(data: Any) -> Any:
    """
    Recursively removes any fields whose keys indicate passwords, tokens, hashes,
    2FA secrets, API keys, or session security credentials.
    """
    if isinstance(data, dict):
        clean: Dict[str, Any] = {}
        for k, v in data.items():
            k_lower = str(k).lower()
            if any(s in k_lower for s in _SECRET_KEY_SUBSTRINGS):
                continue
            clean[k] = _sanitize_record(v)
        return clean
    if isinstance(data, list):
        return [_sanitize_record(item) for item in data]
    return data


def _parse_json_field(raw_val: Any, default: Any) -> Any:
    if raw_val is None or raw_val == "":
        return default
    if isinstance(raw_val, (dict, list)):
        return raw_val
    try:
        return json.loads(raw_val)
    except Exception:
        return default


def _table_exists(cursor: sqlite3.Cursor, table_name: str) -> bool:
    cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    )
    return cursor.fetchone() is not None


def _table_columns(cursor: sqlite3.Cursor, table_name: str) -> set:
    if not _table_exists(cursor, table_name):
        return set()
    cursor.execute(build_pragma_table_info_sql(table_name, allowlist=_EXPORT_TABLE_ALLOWLIST))
    return {row["name"] for row in cursor.fetchall()}


def _transform_analysis_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["results"] = _parse_json_field(rec.pop("results_json", None), {})
    return rec


def _transform_interview_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["questions"] = _parse_json_field(rec.pop("questions_json", None), [])
    rec["answers"] = _parse_json_field(rec.pop("answers_json", None), [])
    style_raw = rec.get("interviewer_style")
    if not style_raw and rec["questions"] and isinstance(rec["questions"][0], dict):
        style_raw = rec["questions"][0].get("interviewer_style")
    rec["interviewer_style"] = style_raw or "friendly"
    return rec


def _transform_bookmark_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["problem"] = _parse_json_field(rec.pop("problem_data", None), {})
    return rec


def _transform_batch_comparison_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["companies"] = _parse_json_field(rec.pop("companies_json", None), [])
    rec["results"] = _parse_json_field(rec.pop("results_json", None), {})
    return rec


def _transform_coding_submission_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["test_results"] = _parse_json_field(rec.pop("test_results_json", None), [])
    return rec


def _transform_aptitude_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["topic_accuracy"] = _parse_json_field(rec.pop("topic_accuracy_json", None), {})
    rec["weak_topics"] = _parse_json_field(rec.pop("weak_topics_json", None), [])
    rec["results"] = _parse_json_field(rec.pop("results_json", None), {})
    return rec


def _transform_gd_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["feedback"] = _parse_json_field(rec.pop("feedback_json", None), {})
    return rec


def _transform_hackathon_achievement_row(row: sqlite3.Row) -> Dict[str, Any]:
    rec = dict(row)
    rec["suggested_bullets"] = _parse_json_field(rec.pop("suggested_bullets_json", None), [])
    rec["added_to_resume"] = bool(rec.get("added_to_resume"))
    return rec


def _fetch_profile_section(conn: sqlite3.Connection, sid: str) -> Dict[str, Any]:
    cursor = conn.cursor()
    user_cols = _table_columns(cursor, "users")
    user_select_cols = [
        c
        for c in ("id", "name", "email", "role", "created_at", "is_verified")
        if c in user_cols
    ]
    if user_select_cols:
        cursor.execute(
            build_select_sql(
                "users",
                columns=user_select_cols,
                where_sql="WHERE id = ?",
                table_allowlist=_EXPORT_TABLE_ALLOWLIST,
            ),
            (sid,),
        )
        user_row = cursor.fetchone()
        user_profile = dict(user_row) if user_row else {"id": sid, "name": "Anonymous Candidate"}
    else:
        user_profile = {"id": sid, "name": "Anonymous Candidate"}

    candidate_profile: Dict[str, Any] = {}
    if _table_exists(cursor, "student_profiles"):
        cursor.execute("SELECT * FROM student_profiles WHERE student_id = ?", (sid,))
        sp_row = cursor.fetchone()
        if sp_row:
            candidate_profile = dict(sp_row)

    return _sanitize_record(
        {
            "account": user_profile,
            "placement_profile": candidate_profile,
        }
    )


def _iter_section_rows(
    conn: sqlite3.Connection,
    sid: str,
    table_name: str,
    sql_builder: Callable[[sqlite3.Cursor], Optional[Tuple[str, tuple]]],
    transform_fn: Optional[Callable[[sqlite3.Row], Dict[str, Any]]] = None,
    batch_size: int = 50,
) -> Generator[Dict[str, Any], None, None]:
    """Stream rows for a single user-owned section using bounded SQLite fetchmany batches."""
    cursor = conn.cursor()
    if not _table_exists(cursor, table_name):
        return
    built = sql_builder(cursor)
    if not built:
        return
    query, params = built
    cursor.execute(query, params)
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break
        for row in rows:
            record = transform_fn(row) if transform_fn else dict(row)
            yield _sanitize_record(record)


def _build_analyses_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "analyses")
    wanted = [
        c
        for c in (
            "id",
            "resume_filename",
            "company_name",
            "job_description",
            "results_json",
            "version_number",
            "target_role",
            "created_at",
        )
        if c in cols
    ]
    if not wanted:
        return None
    return (
        build_select_sql(
            "analyses",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY created_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_applications_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "job_applications")
    wanted = [
        c
        for c in (
            "id",
            "company_name",
            "role_title",
            "status",
            "application_date",
            "job_url",
            "location",
            "job_type",
            "notes",
            "created_at",
        )
        if c in cols
    ]
    if not wanted:
        return None
    order_clause = (
        "ORDER BY application_date DESC"
        if "application_date" in cols
        else "ORDER BY created_at DESC"
    )
    return (
        build_select_sql(
            "job_applications",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql=order_clause,
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_notes_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "interview_preparation_notes")
    wanted = [c for c in ("id", "title", "description", "category", "created_at", "updated_at") if c in cols]
    if not wanted:
        return None
    return (
        build_select_sql(
            "interview_preparation_notes",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY updated_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_interviews_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    if not _table_exists(cursor, "analyses"):
        return None
    cols = _table_columns(cursor, "interviews")
    if "interviewer_style" in cols:
        return (
            """
            SELECT i.id, i.analysis_id, i.current_question_index, i.questions_json, i.answers_json, i.completed, i.interviewer_style
            FROM interviews i
            JOIN analyses a ON i.analysis_id = a.id
            WHERE a.student_id = ?
            """,
            (sid,),
        )
    return (
        """
        SELECT i.id, i.analysis_id, i.current_question_index, i.questions_json, i.answers_json, i.completed
        FROM interviews i
        JOIN analyses a ON i.analysis_id = a.id
        WHERE a.student_id = ?
        """,
        (sid,),
    )


def _build_coding_bookmarks_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "bookmarked_coding_questions")
    wanted = [c for c in ("id", "problem_id", "problem_data", "created_at") if c in cols]
    if not wanted:
        return None
    return (
        build_select_sql(
            "bookmarked_coding_questions",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY created_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_interview_bookmarks_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "bookmarked_interview_questions")
    wanted = [
        c
        for c in (
            "id",
            "question_id",
            "question_text",
            "category",
            "company_name",
            "notes",
            "is_practiced",
            "practice_answer",
            "created_at",
        )
        if c in cols
    ]
    if not wanted:
        return None
    return (
        build_select_sql(
            "bookmarked_interview_questions",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY created_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_annotations_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "analysis_annotations")
    wanted = [
        c
        for c in ("id", "analysis_id", "annotation_type", "section", "content", "created_at", "updated_at")
        if c in cols
    ]
    if not wanted:
        return None
    return (
        build_select_sql(
            "analysis_annotations",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY updated_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_calendar_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "preparation_calendar_events")
    wanted = [
        c
        for c in (
            "id",
            "title",
            "event_type",
            "event_date",
            "event_time",
            "company_name",
            "description",
            "priority",
            "completed",
        )
        if c in cols
    ]
    if not wanted:
        return None
    return (
        build_select_sql(
            "preparation_calendar_events",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY event_date ASC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_batch_comparisons_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "batch_comparisons")
    wanted = [c for c in ("id", "resume_filename", "companies_json", "results_json", "created_at") if c in cols]
    if not wanted or "student_id" not in cols:
        return None
    return (
        build_select_sql(
            "batch_comparisons",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY created_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_coding_submissions_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "coding_submissions")
    wanted = [
        c
        for c in (
            "id",
            "analysis_id",
            "question_title",
            "company_name",
            "language",
            "code",
            "passed",
            "score",
            "tests_passed",
            "total_tests",
            "test_results_json",
            "complexity_analysis",
            "feedback",
            "submitted_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        build_select_sql(
            "coding_submissions",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY submitted_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_aptitude_attempts_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "aptitude_attempts")
    wanted = [
        c
        for c in (
            "id",
            "test_category",
            "total_questions",
            "correct_count",
            "score_percentage",
            "time_taken_seconds",
            "time_limit_seconds",
            "timed_out",
            "topic_accuracy_json",
            "weak_topics_json",
            "results_json",
            "created_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        build_select_sql(
            "aptitude_attempts",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY created_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_gd_attempts_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "gd_practice_attempts")
    wanted = [
        c
        for c in (
            "id",
            "topic_id",
            "topic_title",
            "category",
            "contribution_type",
            "contribution_text",
            "word_count",
            "overall_score",
            "content_score",
            "structure_score",
            "balance_score",
            "clarity_score",
            "stronger_opening",
            "missed_counterpoint",
            "feedback_json",
            "created_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        build_select_sql(
            "gd_practice_attempts",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY created_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _build_hackathon_achievements_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "hackathon_achievements")
    wanted = [
        c
        for c in (
            "id",
            "event_name",
            "event_date",
            "event_year",
            "role",
            "project_name",
            "result",
            "project_link",
            "added_to_resume",
            "suggested_bullets_json",
            "created_at",
            "updated_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        f"SELECT {', '.join(wanted)} FROM hackathon_achievements WHERE student_id = ? ORDER BY event_year DESC, event_date DESC",
        (sid,),
    )


def _build_tracked_courses_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "student_courses")
    wanted = [
        c
        for c in (
            "id",
            "course_title",
            "platform",
            "course_url",
            "target_skill",
            "progress_pct",
            "status",
            "resume_line",
            "notes",
            "completed_at",
            "created_at",
            "updated_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        f"SELECT {', '.join(wanted)} FROM student_courses WHERE student_id = ? ORDER BY updated_at DESC, created_at DESC",
        (sid,),
    )


def _build_post_interview_journal_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "post_interview_journal_entries")
    wanted = [
        c
        for c in (
            "id",
            "company_name",
            "round_type",
            "outcome",
            "interview_date",
            "entry_month",
            "questions_remembered_json",
            "what_went_well",
            "what_to_improve",
            "themes_json",
            "created_at",
            "updated_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        build_select_sql(
            "post_interview_journal_entries",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY interview_date DESC, updated_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _transform_journal_row(rec: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(rec)
    for json_col, out_col in (
        ("questions_remembered_json", "questions_remembered"),
        ("themes_json", "themes"),
    ):
        raw_val = out.pop(json_col, "[]")
        try:
            parsed = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
            out[out_col] = parsed if isinstance(parsed, list) else []
        except Exception:
            out[out_col] = []
    return out


def _build_answer_blocks_query(cursor: sqlite3.Cursor, sid: str) -> Optional[Tuple[str, tuple]]:
    cols = _table_columns(cursor, "student_answer_blocks")
    wanted = [
        c
        for c in (
            "id",
            "title",
            "category",
            "content",
            "template_key",
            "is_prefilled",
            "last_reviewed_at",
            "created_at",
            "updated_at",
        )
        if c in cols
    ]
    if not wanted or "student_id" not in cols:
        return None
    return (
        build_select_sql(
            "student_answer_blocks",
            columns=wanted,
            where_sql="WHERE student_id = ?",
            order_by_sql="ORDER BY is_prefilled DESC, updated_at DESC",
            table_allowlist=_EXPORT_TABLE_ALLOWLIST,
        ),
        (sid,),
    )


def _transform_answer_block_row(rec: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(rec)
    if "is_prefilled" in out:
        out["is_prefilled"] = bool(out["is_prefilled"])
    last_reviewed = str(out.get("last_reviewed_at") or "")
    out["last_reviewed_date"] = last_reviewed[:10] if len(last_reviewed) >= 10 else last_reviewed
    return out


_EXPORT_SECTIONS = (
    ("placement_analyses", "analyses", _build_analyses_query, _transform_analysis_row),
    ("job_applications", "job_applications", _build_applications_query, None),
    ("preparation_notes", "interview_preparation_notes", _build_notes_query, None),
    ("mock_interviews", "interviews", _build_interviews_query, _transform_interview_row),
    ("coding_bookmarks", "bookmarked_coding_questions", _build_coding_bookmarks_query, _transform_bookmark_row),
    ("interview_bookmarks", "bookmarked_interview_questions", _build_interview_bookmarks_query, None),
    ("analysis_annotations", "analysis_annotations", _build_annotations_query, None),
    ("calendar_events", "preparation_calendar_events", _build_calendar_query, None),
    ("batch_comparisons", "batch_comparisons", _build_batch_comparisons_query, _transform_batch_comparison_row),
    ("coding_submissions", "coding_submissions", _build_coding_submissions_query, _transform_coding_submission_row),
    ("aptitude_attempts", "aptitude_attempts", _build_aptitude_attempts_query, _transform_aptitude_row),
    ("gd_practice_attempts", "gd_practice_attempts", _build_gd_attempts_query, _transform_gd_row),
    ("tracked_courses", "student_courses", _build_tracked_courses_query, None),
    ("hackathon_achievements", "hackathon_achievements", _build_hackathon_achievements_query, _transform_hackathon_achievement_row),
    ("post_interview_journal_entries", "post_interview_journal_entries", _build_post_interview_journal_query, _transform_journal_row),
    ("answer_blocks", "student_answer_blocks", _build_answer_blocks_query, _transform_answer_block_row),
)


def _build_summary_counts(counts: Dict[str, int]) -> Dict[str, int]:
    return {
        "analyses_count": counts.get("placement_analyses", 0),
        "job_applications_count": counts.get("job_applications", 0),
        "notes_count": counts.get("preparation_notes", 0),
        "interviews_count": counts.get("mock_interviews", 0),
        "bookmarks_count": counts.get("coding_bookmarks", 0) + counts.get("interview_bookmarks", 0),
        "calendar_events_count": counts.get("calendar_events", 0),
        "annotations_count": counts.get("analysis_annotations", 0),
        "batch_comparisons_count": counts.get("batch_comparisons", 0),
        "coding_submissions_count": counts.get("coding_submissions", 0),
        "aptitude_attempts_count": counts.get("aptitude_attempts", 0),
        "gd_practice_attempts_count": counts.get("gd_practice_attempts", 0),
        "tracked_courses_count": counts.get("tracked_courses", 0),
        "hackathon_achievements_count": counts.get("hackathon_achievements", 0),
        "post_interview_journal_entries_count": counts.get("post_interview_journal_entries", 0),
        "answer_blocks_count": counts.get("answer_blocks", 0),
    }


STUDENT_EXPORT_SCHEMA_VERSION = "1.0.0"


def _metadata_payload(sid: str) -> Dict[str, Any]:
    return {
        "schema_version": STUDENT_EXPORT_SCHEMA_VERSION,
        "export_version": STUDENT_EXPORT_SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "student_id": sid,
        "data_controller": "AI Campus Placement Agent",
    }


def build_student_data_export_manifest(student_id: str) -> Dict[str, Any]:
    """
    Compile all sanitized personal data points associated with the signed-in student
    into a dictionary. Excludes sensitive credentials and other users' records.
    """
    sid = (student_id or "").strip()
    if not sid:
        raise ValueError("Student identifier is required for personal data export.")

    with get_db_connection() as conn:
        manifest: Dict[str, Any] = {
            "schema_version": STUDENT_EXPORT_SCHEMA_VERSION,
            "metadata": _metadata_payload(sid),
            "profile": _fetch_profile_section(conn, sid),
        }
        counts: Dict[str, int] = {}
        for section_key, table_name, query_builder, transform_fn in _EXPORT_SECTIONS:
            items = list(
                _iter_section_rows(
                    conn,
                    sid,
                    table_name,
                    lambda c, qb=query_builder: qb(c, sid),
                    transform_fn=transform_fn,
                )
            )
            manifest[section_key] = items
            counts[section_key] = len(items)

        manifest["summary_counts"] = _build_summary_counts(counts)
        return _sanitize_record(manifest)


def stream_student_data_json_chunks(
    student_id: str,
    batch_size: int = 50,
    chunk_target_chars: int = 16384,
) -> Generator[str, None, None]:
    """
    Stream the signed-in student's personal data JSON export incrementally in bounded
    SQLite batches without loading large histories into memory or blocking the worker.
    """
    sid = (student_id or "").strip()
    if not sid:
        raise ValueError("Student identifier is required for personal data export.")

    counts: Dict[str, int] = {}
    with get_db_connection() as conn:
        metadata_json = json.dumps(_metadata_payload(sid), ensure_ascii=False)
        profile_json = json.dumps(_fetch_profile_section(conn, sid), ensure_ascii=False)
        schema_ver_json = json.dumps(STUDENT_EXPORT_SCHEMA_VERSION)
        yield f'{{\n  "schema_version": {schema_ver_json},\n  "metadata": {metadata_json},\n  "profile": {profile_json}'

        for section_key, table_name, query_builder, transform_fn in _EXPORT_SECTIONS:
            buffer: List[str] = [f',\n  "{section_key}": [']
            buffer_len = len(buffer[0])
            row_count = 0

            for record in _iter_section_rows(
                conn,
                sid,
                table_name,
                lambda c, qb=query_builder: qb(c, sid),
                transform_fn=transform_fn,
                batch_size=batch_size,
            ):
                serialized = json.dumps(record, ensure_ascii=False)
                prefix = "\n    " if row_count == 0 else ",\n    "
                piece = prefix + serialized
                buffer.append(piece)
                buffer_len += len(piece)
                row_count += 1

                if buffer_len >= chunk_target_chars:
                    yield "".join(buffer)
                    buffer.clear()
                    buffer_len = 0

            counts[section_key] = row_count
            closing = "\n  ]" if row_count > 0 else "]"
            buffer.append(closing)
            yield "".join(buffer)

        summary_json = json.dumps(_build_summary_counts(counts), ensure_ascii=False)
        yield f',\n  "summary_counts": {summary_json}\n}}'


def generate_student_data_zip_package(student_id: str) -> io.BytesIO:
    """
    Package the signed-in candidate's personal data into an in-memory ZIP archive
    containing categorized JSON files and an informative README.md summary.
    """
    manifest = build_student_data_export_manifest(student_id)

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "student_placement_data_complete.json",
            json.dumps(manifest, indent=2, ensure_ascii=False),
        )
        zf.writestr("profile.json", json.dumps(manifest["profile"], indent=2))
        zf.writestr("job_applications.json", json.dumps(manifest["job_applications"], indent=2))
        zf.writestr("placement_analyses.json", json.dumps(manifest["placement_analyses"], indent=2))
        zf.writestr("preparation_notes.json", json.dumps(manifest["preparation_notes"], indent=2))
        zf.writestr("mock_interviews.json", json.dumps(manifest["mock_interviews"], indent=2))
        zf.writestr("coding_bookmarks.json", json.dumps(manifest["coding_bookmarks"], indent=2))
        if manifest.get("interview_bookmarks"):
            zf.writestr("interview_bookmarks.json", json.dumps(manifest["interview_bookmarks"], indent=2))
        if manifest.get("analysis_annotations"):
            zf.writestr("analysis_annotations.json", json.dumps(manifest["analysis_annotations"], indent=2))
        zf.writestr("calendar_events.json", json.dumps(manifest["calendar_events"], indent=2))
        for extra_key in (
            "batch_comparisons",
            "coding_submissions",
            "aptitude_attempts",
            "gd_practice_attempts",
            "tracked_courses",
            "hackathon_achievements",
            "post_interview_journal_entries",
            "answer_blocks",
        ):
            if manifest.get(extra_key):
                zf.writestr(f"{extra_key}.json", json.dumps(manifest[extra_key], indent=2))

        summary_md = f"""# Personal Placement Preparation Data Export
**Student ID:** `{student_id}`
**Export Date:** {manifest['metadata']['exported_at']}
**Application:** AI Campus Placement Agent

---

## Summary of Exported Records
- **Placement Analyses:** {manifest['summary_counts']['analyses_count']}
- **Job Applications Tracked:** {manifest['summary_counts']['job_applications_count']}
- **Preparation Notes:** {manifest['summary_counts']['notes_count']}
- **Mock Interviews Completed:** {manifest['summary_counts']['interviews_count']}
- **Bookmarked Questions:** {manifest['summary_counts']['bookmarks_count']}
- **Scheduled Calendar Events:** {manifest['summary_counts']['calendar_events_count']}
- **Tracked Courses:** {manifest['summary_counts']['tracked_courses_count']}
- **Saved Answer Blocks:** {manifest['summary_counts']['answer_blocks_count']}

---

## Security & Privacy Notice
All sensitive authentication credentials, including passwords, secret hashes, 2FA secrets,
API keys, and session keys, have been excluded from this archive. Generated on demand and
never retained on the server.
"""
        zf.writestr("README.md", summary_md)

    zip_buffer.seek(0)
    return zip_buffer
