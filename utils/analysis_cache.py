import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from config import Config
from db.connection import open_sqlite_connection


def _normalize_text(text: str) -> str:
    """Normalizes whitespace so minor formatting differences produce consistent hashes."""
    return " ".join((text or "").strip().split())


def _canonical_options(options: Optional[Dict[str, Any]]) -> str:
    """Produces a deterministic JSON representation of selected analysis options."""
    safe_options = options or {}
    return json.dumps(safe_options, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_analysis_hash(
    resume_text: str,
    job_description: str = "",
    company_name: str = "",
    prompt_version: Optional[str] = None,
    simple_english: bool = False,
    response_language: str = "en",
) -> str:
    """
    Compute a deterministic SHA-256 hex digest for (resume_text, job_description, company_name, prompt_version).
    Used by /analyze routes to detect identical re-submissions and serve cached results without calling Gemini.
    Preserves exact legacy hash when `simple_english` is False and `response_language` is 'en'.
    """
    active_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()
    parts = [
        f"prompt_version:{active_version}",
        f"company:{_normalize_text(company_name).lower()}",
        f"jd:{_normalize_text(job_description)}",
        f"resume:{_normalize_text(resume_text)}",
    ]
    if simple_english:
        parts.append("simple_english:1")
    clean_lang = str(response_language or "en").strip().lower()
    if clean_lang and clean_lang != "en":
        parts.append(f"output_language:{clean_lang}")
    payload = "|".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_analysis_cache_key(
    user_id: str,
    extracted_text: str,
    selected_options: Optional[Dict[str, Any]] = None,
    prompt_version: Optional[str] = None,
) -> str:
    """
    Builds a deterministic SHA-256 cache key scoped strictly to `user_id` from:
      - user_id (prevents any cross-user cache sharing)
      - normalized extracted resume text
      - selected options (company, target_role, job_description, redact_pii, etc.)
      - active prompt_version
    """
    clean_user = (user_id or "").strip()
    if not clean_user:
        raise ValueError("A non-empty user_id is required to build an isolated cache key.")

    active_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()

    payload_to_hash = "|".join(
        [
            f"user:{clean_user}",
            f"prompt_version:{active_version}",
            f"text:{_normalize_text(extracted_text)}",
            f"options:{_canonical_options(selected_options)}",
        ]
    )
    digest = hashlib.sha256(payload_to_hash.encode("utf-8")).hexdigest()
    return f"acache:{active_version}:{digest}"


def _get_cache_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = str(db_path or Config.DATABASE_PATH)
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_cache (
            cache_key TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_hash_cache (
            cache_key TEXT PRIMARY KEY,
            input_hash TEXT NOT NULL,
            student_id TEXT NOT NULL,
            analysis_id TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_analysis_cache_user_ver ON analysis_cache(user_id, prompt_version)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_analysis_hash_lookup ON analysis_hash_cache(input_hash, student_id, prompt_version)"
    )
    return conn


def purge_stale_or_expired_entries(
    active_prompt_version: Optional[str] = None,
    db_path: Optional[str] = None,
) -> int:
    """
    Automatically invalidates and removes entries that are either:
      1. Past their `expires_at` timestamp, OR
      2. Bound to an outdated `prompt_version`.
    """
    current_version = str(
        active_prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = _get_cache_conn(db_path)
    try:
        cur1 = conn.execute(
            "DELETE FROM analysis_cache WHERE expires_at <= ? OR prompt_version != ?",
            (now_iso, current_version),
        )
        cur2 = conn.execute(
            "DELETE FROM analysis_hash_cache WHERE expires_at <= ? OR prompt_version != ?",
            (now_iso, current_version),
        )
        conn.commit()
        return int(cur1.rowcount or 0) + int(cur2.rowcount or 0)
    finally:
        conn.close()


def _get_cached_analysis_by_hash(
    input_hash: str,
    *,
    student_id: str = "default_student",
    prompt_version: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    clean_hash = (input_hash or "").strip()
    clean_student = (student_id or "default_student").strip() or "default_student"
    if not clean_hash:
        return None

    active_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()
    now = datetime.now(timezone.utc)
    cache_key = f"{clean_student}:{active_version}:{clean_hash}"

    conn = _get_cache_conn(db_path)
    try:
        conn.execute(
            "DELETE FROM analysis_hash_cache WHERE expires_at <= ? OR prompt_version != ?",
            (now.isoformat(), active_version),
        )
        conn.commit()

        ref_row = conn.execute(
            """
            SELECT analysis_id, expires_at, created_at
            FROM analysis_hash_cache
            WHERE cache_key = ? AND student_id = ? AND prompt_version = ?
            """,
            (cache_key, clean_student, active_version),
        ).fetchone()
        if not ref_row:
            return None

        if datetime.fromisoformat(ref_row["expires_at"]) <= now:
            conn.execute("DELETE FROM analysis_hash_cache WHERE cache_key = ?", (cache_key,))
            conn.commit()
            return None

        try:
            a_row = conn.execute(
                "SELECT * FROM analyses WHERE id = ?",
                (ref_row["analysis_id"],),
            ).fetchone()
        except sqlite3.OperationalError:
            a_row = None

        if not a_row:
            return None

        record = dict(a_row)
        raw_results = record.get("results_json") or record.get("result_json") or "{}"
        try:
            parsed_results = json.loads(raw_results) if isinstance(raw_results, str) else dict(raw_results)
        except (json.JSONDecodeError, TypeError):
            parsed_results = {}

        if isinstance(parsed_results, dict) and (
            parsed_results.get("is_basic_analysis") or parsed_results.get("ai_unavailable")
        ):
            return None

        record["results"] = parsed_results
        record["result"] = parsed_results
        record["_cache"] = {
            "hit": True,
            "input_hash": clean_hash,
            "cache_key": cache_key,
            "prompt_version": active_version,
            "created_at": ref_row["created_at"],
            "expires_at": ref_row["expires_at"],
        }
        return record
    finally:
        conn.close()


def _set_cached_analysis_by_hash(
    *,
    input_hash: str,
    analysis_id: str,
    student_id: str = "default_student",
    prompt_version: Optional[str] = None,
    ttl_seconds: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    clean_hash = (input_hash or "").strip()
    clean_analysis_id = (analysis_id or "").strip()
    clean_student = (student_id or "default_student").strip() or "default_student"
    if not clean_hash or not clean_analysis_id:
        return None

    active_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()
    ttl = int(
        ttl_seconds
        if ttl_seconds is not None
        else getattr(Config, "ANALYSIS_CACHE_TTL_SECONDS", 86400)
    )
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=max(1, ttl))
    cache_key = f"{clean_student}:{active_version}:{clean_hash}"

    conn = _get_cache_conn(db_path)
    try:
        # Never cache rule-based basic fallback results (#849)
        try:
            a_row = conn.execute(
                "SELECT * FROM analyses WHERE id = ?",
                (clean_analysis_id,),
            ).fetchone()
            if a_row:
                a_dict = dict(a_row)
                raw_results = a_dict.get("results_json") or a_dict.get("result_json") or "{}"
                parsed = json.loads(raw_results) if isinstance(raw_results, str) else dict(raw_results)
                if isinstance(parsed, dict) and (parsed.get("is_basic_analysis") or parsed.get("ai_unavailable")):
                    return None
        except Exception:
            pass

        conn.execute(
            """
            INSERT INTO analysis_hash_cache (
                cache_key, input_hash, student_id, analysis_id, prompt_version, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                analysis_id = excluded.analysis_id,
                prompt_version = excluded.prompt_version,
                created_at = excluded.created_at,
                expires_at = excluded.expires_at
            """,
            (
                cache_key,
                clean_hash,
                clean_student,
                clean_analysis_id,
                active_version,
                now.isoformat(),
                expires_at.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "cached": True,
        "cache_key": cache_key,
        "input_hash": clean_hash,
        "analysis_id": clean_analysis_id,
        "expires_at": expires_at.isoformat(),
    }


def get_cached_analysis(
    user_id: Optional[str] = None,
    extracted_text: Optional[str] = None,
    selected_options: Optional[Dict[str, Any]] = None,
    prompt_version: Optional[str] = None,
    db_path: Optional[str] = None,
    *,
    input_hash: Optional[str] = None,
    student_id: Optional[str] = None,
    force_refresh: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Retrieve a valid, unexpired cached analysis.
    Supports both:
      1. Coordinator key lookup: `(user_id, extracted_text, selected_options, ...)`
      2. Route SHA-256 hash lookup: `(input_hash, student_id=...)`
    """
    if force_refresh or not getattr(Config, "ANALYSIS_CACHE_ENABLED", True):
        return None

    # Route / SHA-256 hash lookup path
    if input_hash is not None or (extracted_text is None and selected_options is None and user_id is not None):
        target_hash = input_hash if input_hash is not None else str(user_id)
        return _get_cached_analysis_by_hash(
            target_hash,
            student_id=student_id or "default_student",
            prompt_version=prompt_version,
            db_path=db_path,
        )

    clean_user = (user_id or "").strip()
    if not clean_user or extracted_text is None:
        return None

    active_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()
    cache_key = build_analysis_cache_key(
        user_id=clean_user,
        extracted_text=extracted_text,
        selected_options=selected_options,
        prompt_version=active_version,
    )

    now = datetime.now(timezone.utc)
    conn = _get_cache_conn(db_path)
    try:
        conn.execute(
            "DELETE FROM analysis_cache WHERE expires_at <= ? OR prompt_version != ?",
            (now.isoformat(), active_version),
        )
        conn.commit()

        row = conn.execute(
            """
            SELECT result_json, created_at, expires_at, prompt_version
            FROM analysis_cache
            WHERE cache_key = ? AND user_id = ? AND prompt_version = ?
            """,
            (cache_key, clean_user, active_version),
        ).fetchone()

        if not row:
            return None

        expires_at = datetime.fromisoformat(row["expires_at"])
        if expires_at <= now:
            conn.execute("DELETE FROM analysis_cache WHERE cache_key = ?", (cache_key,))
            conn.commit()
            return None

        payload = json.loads(row["result_json"])
        if isinstance(payload, dict) and (payload.get("is_basic_analysis") or payload.get("ai_unavailable")):
            return None

        payload["_cache"] = {
            "hit": True,
            "cache_key": cache_key,
            "prompt_version": row["prompt_version"],
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
        }
        return payload
    finally:
        conn.close()


def set_cached_analysis(
    user_id: Optional[str] = None,
    extracted_text: Optional[str] = None,
    selected_options: Optional[Dict[str, Any]] = None,
    result_payload: Optional[Dict[str, Any]] = None,
    prompt_version: Optional[str] = None,
    ttl_seconds: Optional[int] = None,
    db_path: Optional[str] = None,
    *,
    input_hash: Optional[str] = None,
    analysis_id: Optional[str] = None,
    student_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Store or overwrite a cached analysis with an explicit TTL expiry.
    Supports both Coordinator payload caching and route SHA-256 hash -> analysis_id caching.
    """
    if not getattr(Config, "ANALYSIS_CACHE_ENABLED", True):
        return result_payload

    if input_hash is not None or analysis_id is not None:
        return _set_cached_analysis_by_hash(
            input_hash=str(input_hash or ""),
            analysis_id=str(analysis_id or ""),
            student_id=student_id or "default_student",
            prompt_version=prompt_version,
            ttl_seconds=ttl_seconds,
            db_path=db_path,
        )

    if result_payload is None:
        return None
    if isinstance(result_payload, dict) and (
        result_payload.get("is_basic_analysis") or result_payload.get("ai_unavailable")
    ):
        return result_payload

    clean_user = (user_id or "").strip()
    if not clean_user:
        raise ValueError("Cannot cache analysis without a valid user_id.")

    active_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()
    ttl = int(
        ttl_seconds
        if ttl_seconds is not None
        else getattr(Config, "ANALYSIS_CACHE_TTL_SECONDS", 86400)
    )

    cache_key = build_analysis_cache_key(
        user_id=clean_user,
        extracted_text=extracted_text or "",
        selected_options=selected_options,
        prompt_version=active_version,
    )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=max(1, ttl))

    clean_payload = {k: v for k, v in result_payload.items() if k != "_cache"}

    conn = _get_cache_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO analysis_cache (
                cache_key, user_id, prompt_version, result_json, created_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                result_json = excluded.result_json,
                prompt_version = excluded.prompt_version,
                created_at = excluded.created_at,
                expires_at = excluded.expires_at
            """,
            (
                cache_key,
                clean_user,
                active_version,
                json.dumps(clean_payload, ensure_ascii=False),
                now.isoformat(),
                expires_at.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    enriched = dict(clean_payload)
    enriched["_cache"] = {
        "hit": False,
        "cache_key": cache_key,
        "prompt_version": active_version,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
    }
    return enriched
