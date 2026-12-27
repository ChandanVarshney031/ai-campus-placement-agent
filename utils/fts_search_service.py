from __future__ import annotations

import html
import logging
import re
import sqlite3
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

FTS_TABLE_NAME = "student_notes_questions_fts"
_HIGHLIGHT_START_SENTINEL = "\uE000"
_HIGHLIGHT_END_SENTINEL = "\uE001"


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def sanitize_fts5_query(raw_query: str, *, prefix_match: bool = True) -> str:
    """
    Convert arbitrary user text into an FTS5-safe MATCH expression.
    Strips punctuation/operators (`AND`, `OR`, `NOT`, `NEAR`, `:`, `*`, quotes, etc.)
    by extracting alphanumeric tokens and wrapping each as `"token"*` (or `"token"`).
    Returns empty string if no searchable tokens exist.
    """
    cleaned = str(raw_query or "").strip()
    if not cleaned:
        return ""

    raw_tokens = re.findall(r"[0-9A-Za-z_]+", cleaned)
    if not raw_tokens:
        return ""

    deduped: List[str] = []
    seen: set[str] = set()
    for tok in raw_tokens[:12]:
        safe_tok = tok.replace('"', "")
        low = safe_tok.lower()
        if not safe_tok or low in seen:
            continue
        seen.add(low)
        deduped.append(f'"{safe_tok}"*' if prefix_match else f'"{safe_tok}"')

    return " ".join(deduped)


def format_safe_highlighted_snippet(raw_snippet: str) -> str:
    """
    Escape HTML entities in FTS5 snippet output while converting internal highlight
    sentinel markers (`\\uE000` / `\\uE001`) into `<mark>...</mark>` tags safely.
    """
    text = str(raw_snippet or "")
    # Escape all untrusted HTML characters before restoring highlight tags
    escaped = html.escape(text, quote=True)
    return (
        escaped.replace(_HIGHLIGHT_START_SENTINEL, "<mark>")
        .replace(_HIGHLIGHT_END_SENTINEL, "</mark>")
    )


def ensure_fts5_search_index(conn: sqlite3.Connection, *, force_rebuild: bool = False) -> None:
    """
    Ensure the FTS5 virtual table (`student_notes_questions_fts`) and triggers exist
    for `job_applications` (application notes) and `bookmarked_interview_questions` (saved questions).
    Triggers keep FTS5 automatically synchronized across INSERT, UPDATE, and DELETE.
    """
    conn.execute(
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS {FTS_TABLE_NAME} USING fts5(
            source_type UNINDEXED,
            source_id UNINDEXED,
            student_id UNINDEXED,
            title,
            body,
            meta,
            tokenize='porter unicode61'
        )
        """
    )

    has_apps = _table_exists(conn, "job_applications")
    has_saved_q = _table_exists(conn, "bookmarked_interview_questions")

    if has_apps:
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_fts_job_app_ai
            AFTER INSERT ON job_applications
            BEGIN
                INSERT INTO {FTS_TABLE_NAME} (source_type, source_id, student_id, title, body, meta)
                VALUES (
                    'application_note',
                    NEW.id,
                    COALESCE(NEW.student_id, 'default_student'),
                    COALESCE(NEW.role_title, '') || ' ' || COALESCE(NEW.company_name, ''),
                    COALESCE(NEW.notes, ''),
                    COALESCE(NEW.status, '') || ' ' || COALESCE(NEW.location, '')
                );
            END
            """
        )
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_fts_job_app_au
            AFTER UPDATE ON job_applications
            BEGIN
                DELETE FROM {FTS_TABLE_NAME}
                WHERE source_type = 'application_note' AND source_id = OLD.id;
                INSERT INTO {FTS_TABLE_NAME} (source_type, source_id, student_id, title, body, meta)
                VALUES (
                    'application_note',
                    NEW.id,
                    COALESCE(NEW.student_id, 'default_student'),
                    COALESCE(NEW.role_title, '') || ' ' || COALESCE(NEW.company_name, ''),
                    COALESCE(NEW.notes, ''),
                    COALESCE(NEW.status, '') || ' ' || COALESCE(NEW.location, '')
                );
            END
            """
        )
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_fts_job_app_ad
            AFTER DELETE ON job_applications
            BEGIN
                DELETE FROM {FTS_TABLE_NAME}
                WHERE source_type = 'application_note' AND source_id = OLD.id;
            END
            """
        )

    if has_saved_q:
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_fts_saved_q_ai
            AFTER INSERT ON bookmarked_interview_questions
            BEGIN
                INSERT INTO {FTS_TABLE_NAME} (source_type, source_id, student_id, title, body, meta)
                VALUES (
                    'saved_question',
                    NEW.id,
                    COALESCE(NEW.student_id, 'default_student'),
                    COALESCE(NEW.question_text, ''),
                    COALESCE(NEW.notes, '') || ' ' || COALESCE(NEW.practice_answer, ''),
                    COALESCE(NEW.category, '') || ' ' || COALESCE(NEW.company_name, '')
                );
            END
            """
        )
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_fts_saved_q_au
            AFTER UPDATE ON bookmarked_interview_questions
            BEGIN
                DELETE FROM {FTS_TABLE_NAME}
                WHERE source_type = 'saved_question' AND source_id = OLD.id;
                INSERT INTO {FTS_TABLE_NAME} (source_type, source_id, student_id, title, body, meta)
                VALUES (
                    'saved_question',
                    NEW.id,
                    COALESCE(NEW.student_id, 'default_student'),
                    COALESCE(NEW.question_text, ''),
                    COALESCE(NEW.notes, '') || ' ' || COALESCE(NEW.practice_answer, ''),
                    COALESCE(NEW.category, '') || ' ' || COALESCE(NEW.company_name, '')
                );
            END
            """
        )
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_fts_saved_q_ad
            AFTER DELETE ON bookmarked_interview_questions
            BEGIN
                DELETE FROM {FTS_TABLE_NAME}
                WHERE source_type = 'saved_question' AND source_id = OLD.id;
            END
            """
        )

    # Backfill existing base rows when FTS index is initially empty or rebuild is requested
    if force_rebuild:
        conn.execute(f"DELETE FROM {FTS_TABLE_NAME}")

    if has_apps:
        conn.execute(
            f"""
            INSERT INTO {FTS_TABLE_NAME} (source_type, source_id, student_id, title, body, meta)
            SELECT
                'application_note',
                a.id,
                COALESCE(a.student_id, 'default_student'),
                COALESCE(a.role_title, '') || ' ' || COALESCE(a.company_name, ''),
                COALESCE(a.notes, ''),
                COALESCE(a.status, '') || ' ' || COALESCE(a.location, '')
            FROM job_applications a
            WHERE NOT EXISTS (
                SELECT 1 FROM {FTS_TABLE_NAME} f
                WHERE f.source_type = 'application_note' AND f.source_id = a.id
            )
            """
        )

    if has_saved_q:
        conn.execute(
            f"""
            INSERT INTO {FTS_TABLE_NAME} (source_type, source_id, student_id, title, body, meta)
            SELECT
                'saved_question',
                q.id,
                COALESCE(q.student_id, 'default_student'),
                COALESCE(q.question_text, ''),
                COALESCE(q.notes, '') || ' ' || COALESCE(q.practice_answer, ''),
                COALESCE(q.category, '') || ' ' || COALESCE(q.company_name, '')
            FROM bookmarked_interview_questions q
            WHERE NOT EXISTS (
                SELECT 1 FROM {FTS_TABLE_NAME} f
                WHERE f.source_type = 'saved_question' AND f.source_id = q.id
            )
            """
        )

    conn.commit()


def search_notes_and_saved_questions_fts(
    conn: sqlite3.Connection,
    *,
    student_id: str,
    query: str,
    source_types: Optional[List[str]] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    """
    Search application notes and saved questions via SQLite FTS5 BM25 ranking
    with XSS-safe escaped snippet highlighting.
    """
    clean_student = str(student_id or "").strip()
    if not clean_student:
        return []

    fts_query = sanitize_fts5_query(query, prefix_match=True)
    if not fts_query:
        return []

    ensure_fts5_search_index(conn)
    conn.row_factory = sqlite3.Row

    where_parts = [f"{FTS_TABLE_NAME} MATCH ?", "student_id = ?"]
    params: List[Any] = [fts_query, clean_student]

    if source_types:
        clean_types = [str(st).strip() for st in source_types if str(st).strip()]
        if clean_types:
            placeholders = ",".join("?" for _ in clean_types)
            where_parts.append(f"source_type IN ({placeholders})")
            params.extend(clean_types)

    safe_limit = max(1, min(100, int(limit or 30)))

    # bm25 returns smaller (more negative) values for stronger relevance matches
    rows = conn.execute(
        f"""
        SELECT
            source_type,
            source_id,
            title,
            meta,
            bm25({FTS_TABLE_NAME}, 2.0, 1.5, 0.5) AS bm25_score,
            snippet({FTS_TABLE_NAME}, 3, ?, ?, '...', 18) AS title_hl,
            snippet({FTS_TABLE_NAME}, 4, ?, ?, '...', 24) AS body_hl
        FROM {FTS_TABLE_NAME}
        WHERE {' AND '.join(where_parts)}
        ORDER BY bm25_score ASC
        LIMIT ?
        """,
        [
            _HIGHLIGHT_START_SENTINEL,
            _HIGHLIGHT_END_SENTINEL,
            _HIGHLIGHT_START_SENTINEL,
            _HIGHLIGHT_END_SENTINEL,
            *params,
            safe_limit,
        ],
    ).fetchall()

    results: List[Dict[str, Any]] = []
    for r in rows:
        stype = str(r["source_type"])
        raw_title = str(r["title"] or "")
        safe_body_hl = format_safe_highlighted_snippet(r["body_hl"] or r["title_hl"] or raw_title)
        safe_title_hl = format_safe_highlighted_snippet(r["title_hl"] or raw_title)

        category_label = "Application" if stype == "application_note" else "Saved Question"
        target_url = "/applications" if stype == "application_note" else "/interview/bookmarks"

        results.append(
            {
                "id": str(r["source_id"]),
                "source_type": stype,
                "category": category_label,
                "title": raw_title,
                "highlighted_title": safe_title_hl,
                "snippet": safe_body_hl,
                "meta": str(r["meta"] or ""),
                "rank_score": float(r["bm25_score"]),
                "url": target_url,
            }
        )

    return results
