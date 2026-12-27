"""
Output Language Preference & Reviewed Prompt Directive Helper (#2953)
====================================================================
Lets students choose the explanation output language (remembered across runs
and overridable per analysis run) while keeping scores and technical terms
stable via the single reviewed prompt fragment in `prompts/fragments/`.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
import os
import sqlite3
from typing import Any, Dict, Optional

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.i18n import (
    AI_LANGUAGE_NAMES,
    DEFAULT_LOCALE,
    LOCALE_NAMES,
    SUPPORTED_LOCALES,
    get_ai_language_instruction,
)
from utils.utc_datetime import utc_now_iso

SESSION_OUTPUT_LANGUAGE_KEY = "preferred_output_language"
DEFAULT_OUTPUT_LANGUAGE = DEFAULT_LOCALE


def normalize_output_language(raw: Any) -> str:
    """Normalize an input locale code to a supported output language (`en` fallback)."""
    cleaned = str(raw or "").strip().lower().replace("_", "-")
    if "-" in cleaned:
        cleaned = cleaned.split("-", 1)[0]
    if cleaned in SUPPORTED_LOCALES or cleaned in LOCALE_NAMES:
        return cleaned
    return DEFAULT_OUTPUT_LANGUAGE


def get_supported_output_languages() -> Dict[str, str]:
    """Return mapping of supported output language codes to display names."""
    return {
        code: LOCALE_NAMES.get(code, AI_LANGUAGE_NAMES.get(code, code))
        for code in SUPPORTED_LOCALES
    }


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS output_language_preferences (
            student_id TEXT PRIMARY KEY,
            output_language TEXT NOT NULL DEFAULT 'en',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def get_preferred_output_language(
    student_id: Optional[str] = None,
    session_store: Optional[Mapping[str, Any]] = None,
    *,
    db_path: Optional[str] = None,
) -> str:
    """
    Retrieve the remembered output language for the student/session, defaulting to `'en'`.
    Checks session first (so immediate per-run choices apply seamlessly), then SQLite.
    """
    if session_store is not None:
        raw_sess = session_store.get(SESSION_OUTPUT_LANGUAGE_KEY)
        if raw_sess:
            return normalize_output_language(raw_sess)

    clean_id = str(student_id or "").strip()
    if clean_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            row = conn.execute(
                "SELECT output_language FROM output_language_preferences WHERE student_id = ?",
                (clean_id,),
            ).fetchone()
            if row and row["output_language"]:
                return normalize_output_language(row["output_language"])
        finally:
            conn.close()

    return DEFAULT_OUTPUT_LANGUAGE


def set_preferred_output_language(
    language: Any,
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> str:
    """Validate and persist the chosen output language to session and/or SQLite."""
    normalized = normalize_output_language(language)
    if session_store is not None:
        session_store[SESSION_OUTPUT_LANGUAGE_KEY] = normalized

    clean_id = str(student_id or "").strip()
    if clean_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO output_language_preferences (student_id, output_language, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    output_language = excluded.output_language,
                    updated_at = excluded.updated_at
                """,
                (clean_id, normalized, utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

    return normalized


def resolve_request_output_language(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    explicit_value: Any = None,
    persist: bool = True,
    db_path: Optional[str] = None,
) -> str:
    """
    Resolve output language for a request:
      - If `explicit_value` is non-empty, normalize it and remember it (when `persist=True`).
      - Otherwise return the previously remembered preference (`'en'` if unset).
    """
    if explicit_value is not None and str(explicit_value).strip():
        if persist:
            return set_preferred_output_language(
                explicit_value,
                student_id=student_id,
                session_store=session_store,
                db_path=db_path,
            )
        return normalize_output_language(explicit_value)

    return get_preferred_output_language(
        student_id=student_id,
        session_store=session_store,
        db_path=db_path,
    )


def apply_output_language_instruction(
    system_instruction: str,
    language: Optional[str] = None,
) -> str:
    """
    Attach the single reviewed output-language prompt fragment once for non-English locales.
    Returns `system_instruction` unchanged for English.
    """
    base = str(system_instruction or "")
    norm = normalize_output_language(language)
    directive = get_ai_language_instruction(norm)
    if not directive:
        return base
    if "LANGUAGE REQUIREMENT:" in base:
        return base
    return f"{base}{directive}" if base else directive.lstrip("\n")
