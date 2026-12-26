"""
Placed Senior Placement Stories & Moderation Service (#2430)
============================================================
Lets placed students submit structured placement journey stories (company,
role, branch, graduation year, preparation timeline, mistakes, and advice)
with explicit publishing consent and optional anonymity.

Guarantees:
1. Explicit consent AND administrator approval are required before any story
   appears in public listings.
2. Anonymous stories never expose author name, ID, or contact details in
   public responses.
3. Stories can be filtered by company, branch, graduation year, and keyword.
4. Authors can edit or delete their own stories at any time (`403` otherwise).
"""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

VALID_STATUSES = frozenset({"pending", "approved", "rejected"})
MAX_SHORT_LEN = 120
MAX_TEXT_LEN = 2000


class SeniorStoryError(Exception):
    """Domain validation, permission, or lookup error for senior stories."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _clean_text(value: Any, max_len: int) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    return cleaned[:max_len]


def _clean_multiline(value: Any, max_len: int) -> str:
    cleaned = str(value or "").replace("\r\n", "\n").strip()
    return cleaned[:max_len]


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _parse_year(value: Any) -> int:
    try:
        year = int(value)
    except (TypeError, ValueError) as exc:
        raise SeniorStoryError("Graduation year must be a valid integer.", status_code=400) from exc
    if year < 2000 or year > 2035:
        raise SeniorStoryError("Graduation year must be between 2000 and 2035.", status_code=400)
    return year


def _require_admin(actor_role: Any) -> None:
    role = str(actor_role or "").strip().lower()
    if role not in ("admin", "administrator"):
        raise SeniorStoryError(
            "Forbidden: administrator approval access is required.",
            status_code=403,
        )


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_senior_stories_schema(conn)
    return conn


def ensure_senior_stories_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS senior_stories (
            id TEXT PRIMARY KEY,
            author_id TEXT NOT NULL,
            author_name TEXT DEFAULT '',
            author_contact TEXT DEFAULT '',
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            branch TEXT NOT NULL,
            graduation_year INTEGER NOT NULL,
            prep_timeline TEXT NOT NULL,
            mistakes_made TEXT NOT NULL,
            advice TEXT NOT NULL,
            is_anonymous INTEGER NOT NULL DEFAULT 0,
            consent_given INTEGER NOT NULL DEFAULT 0,
            moderation_status TEXT NOT NULL DEFAULT 'pending',
            moderated_by TEXT DEFAULT '',
            moderation_notes TEXT DEFAULT '',
            moderated_at TEXT DEFAULT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_senior_stories_pub ON senior_stories(moderation_status, consent_given, company, graduation_year)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_senior_stories_author ON senior_stories(author_id, created_at DESC)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS senior_story_moderation_logs (
            id TEXT PRIMARY KEY,
            story_id TEXT NOT NULL,
            action TEXT NOT NULL,
            previous_status TEXT NOT NULL,
            new_status TEXT NOT NULL,
            moderator_id TEXT NOT NULL,
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (story_id) REFERENCES senior_stories(id) ON DELETE CASCADE
        )
        """
    )


def _serialize_story(row: sqlite3.Row, *, include_owner_fields: bool = False) -> Dict[str, Any]:
    is_anon = bool(row["is_anonymous"])
    display_author = "Anonymous Senior" if is_anon else (_clean_text(row["author_name"], 120) or "Placed Senior")

    data: Dict[str, Any] = {
        "id": row["id"],
        "company": row["company"],
        "role": row["role"],
        "branch": row["branch"],
        "graduation_year": int(row["graduation_year"]),
        "prep_timeline": row["prep_timeline"],
        "mistakes_made": row["mistakes_made"],
        "advice": row["advice"],
        "is_anonymous": is_anon,
        "display_author": display_author,
        "author_name": None if is_anon else (_clean_text(row["author_name"], 120) or None),
        "author_contact": None if is_anon else (_clean_text(row["author_contact"], 160) or None),
        "moderation_status": row["moderation_status"],
        "consent_given": bool(row["consent_given"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if include_owner_fields:
        data["author_id"] = row["author_id"]
        data["moderation_notes"] = row["moderation_notes"] or ""
        data["moderated_at"] = row["moderated_at"]
    return data


def submit_senior_story(
    *,
    author_id: str,
    company: str,
    role: str,
    branch: str,
    graduation_year: Any,
    prep_timeline: str,
    mistakes_made: str,
    advice: str,
    consent_given: Any,
    is_anonymous: Any = False,
    author_name: str = "",
    author_contact: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Submits a placed student's story into the admin moderation queue."""
    clean_author_id = _clean_text(author_id, 120)
    if not clean_author_id:
        raise SeniorStoryError("Signed-in author ID is required.", status_code=401)

    if not _parse_bool(consent_given, default=False):
        raise SeniorStoryError(
            "Explicit consent is required before submitting a placement story for review.",
            status_code=400,
        )

    clean_company = _clean_text(company, MAX_SHORT_LEN)
    clean_role = _clean_text(role, MAX_SHORT_LEN)
    clean_branch = _clean_text(branch, 80)
    parsed_year = _parse_year(graduation_year)
    clean_timeline = _clean_multiline(prep_timeline, MAX_TEXT_LEN)
    clean_mistakes = _clean_multiline(mistakes_made, MAX_TEXT_LEN)
    clean_advice = _clean_multiline(advice, MAX_TEXT_LEN)

    if not clean_company or not clean_role or not clean_branch:
        raise SeniorStoryError("Company, role, and branch are required.", status_code=400)
    if not clean_timeline or not clean_mistakes or not clean_advice:
        raise SeniorStoryError(
            "Preparation timeline, mistakes, and advice sections are all required.",
            status_code=400,
        )

    anon_flag = _parse_bool(is_anonymous, default=False)
    clean_name = "" if anon_flag else _clean_text(author_name, MAX_SHORT_LEN)
    clean_contact = "" if anon_flag else _clean_text(author_contact, 160)

    story_id = f"sst_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()

    conn = _get_db_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO senior_stories (
                    id, author_id, author_name, author_contact,
                    company, role, branch, graduation_year,
                    prep_timeline, mistakes_made, advice,
                    is_anonymous, consent_given, moderation_status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'pending', ?, ?)
                """,
                (
                    story_id,
                    clean_author_id,
                    clean_name,
                    clean_contact,
                    clean_company,
                    clean_role,
                    clean_branch,
                    parsed_year,
                    clean_timeline,
                    clean_mistakes,
                    clean_advice,
                    1 if anon_flag else 0,
                    now,
                    now,
                ),
            )
        row = conn.execute(
            "SELECT * FROM senior_stories WHERE id = ?",
            (story_id,),
        ).fetchone()
    finally:
        conn.close()

    return _serialize_story(row, include_owner_fields=True)


def update_own_senior_story(
    *,
    story_id: str,
    author_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Allows the story author to edit their story at any time (`403` otherwise)."""
    clean_sid = _clean_text(story_id, 64)
    clean_aid = _clean_text(author_id, 120)
    if not clean_aid:
        raise SeniorStoryError("Signed-in author ID is required.", status_code=401)
    if not isinstance(updates, dict):
        raise SeniorStoryError("Updates payload must be an object.", status_code=400)

    conn = _get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM senior_stories WHERE id = ?",
            (clean_sid,),
        ).fetchone()
        if not row:
            raise SeniorStoryError(f"Story '{story_id}' not found.", status_code=404)
        if row["author_id"] != clean_aid:
            raise SeniorStoryError("Forbidden: only the author can edit this story.", status_code=403)

        company = _clean_text(updates.get("company", row["company"]), MAX_SHORT_LEN)
        role = _clean_text(updates.get("role", row["role"]), MAX_SHORT_LEN)
        branch = _clean_text(updates.get("branch", row["branch"]), 80)
        grad_year = _parse_year(updates.get("graduation_year", row["graduation_year"]))
        prep_timeline = _clean_multiline(updates.get("prep_timeline", row["prep_timeline"]), MAX_TEXT_LEN)
        mistakes_made = _clean_multiline(updates.get("mistakes_made", row["mistakes_made"]), MAX_TEXT_LEN)
        advice = _clean_multiline(updates.get("advice", row["advice"]), MAX_TEXT_LEN)

        if not company or not role or not branch or not prep_timeline or not mistakes_made or not advice:
            raise SeniorStoryError("Story fields cannot be empty.", status_code=400)

        is_anonymous = _parse_bool(updates.get("is_anonymous", bool(row["is_anonymous"])))
        consent_given = _parse_bool(updates.get("consent_given", bool(row["consent_given"])))
        if is_anonymous:
            author_name = ""
            author_contact = ""
        else:
            author_name = _clean_text(updates.get("author_name", row["author_name"]), MAX_SHORT_LEN)
            author_contact = _clean_text(updates.get("author_contact", row["author_contact"]), 160)

        # Any content change requires fresh admin re-approval; revoking consent also unpublishes.
        content_changed = any(
            [
                company != row["company"],
                role != row["role"],
                branch != row["branch"],
                grad_year != row["graduation_year"],
                prep_timeline != row["prep_timeline"],
                mistakes_made != row["mistakes_made"],
                advice != row["advice"],
            ]
        )
        next_status = row["moderation_status"]
        if not consent_given or content_changed:
            next_status = "pending"

        now = utc_now_iso()
        with conn:
            conn.execute(
                """
                UPDATE senior_stories
                SET company = ?, role = ?, branch = ?, graduation_year = ?,
                    prep_timeline = ?, mistakes_made = ?, advice = ?,
                    is_anonymous = ?, author_name = ?, author_contact = ?,
                    consent_given = ?, moderation_status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    company,
                    role,
                    branch,
                    grad_year,
                    prep_timeline,
                    mistakes_made,
                    advice,
                    1 if is_anonymous else 0,
                    author_name,
                    author_contact,
                    1 if consent_given else 0,
                    next_status,
                    now,
                    clean_sid,
                ),
            )
        updated = conn.execute(
            "SELECT * FROM senior_stories WHERE id = ?",
            (clean_sid,),
        ).fetchone()
    finally:
        conn.close()

    return _serialize_story(updated, include_owner_fields=True)


def delete_own_senior_story(
    *,
    story_id: str,
    author_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Allows the story author to remove their story permanently (`403` otherwise)."""
    clean_sid = _clean_text(story_id, 64)
    clean_aid = _clean_text(author_id, 120)
    if not clean_aid:
        raise SeniorStoryError("Signed-in author ID is required.", status_code=401)

    conn = _get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT id, author_id FROM senior_stories WHERE id = ?",
            (clean_sid,),
        ).fetchone()
        if not row:
            raise SeniorStoryError(f"Story '{story_id}' not found.", status_code=404)
        if row["author_id"] != clean_aid:
            raise SeniorStoryError("Forbidden: only the author can delete this story.", status_code=403)

        with conn:
            conn.execute("DELETE FROM senior_stories WHERE id = ?", (clean_sid,))
    finally:
        conn.close()

    return {"deleted": True, "story_id": clean_sid}


def moderate_senior_story(
    *,
    story_id: str,
    action: str,
    moderator_id: str,
    actor_role: str,
    notes: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Admin-only approval or rejection before a story can be published."""
    _require_admin(actor_role)
    clean_sid = _clean_text(story_id, 64)
    clean_action = str(action or "").strip().lower()
    if clean_action not in ("approve", "approved", "reject", "rejected"):
        raise SeniorStoryError("Moderation action must be 'approve' or 'reject'.", status_code=400)
    new_status = "approved" if clean_action.startswith("approve") else "rejected"
    clean_mod = _clean_text(moderator_id, 120) or "admin"
    clean_notes = _clean_text(notes, 300)
    now = utc_now_iso()

    conn = _get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM senior_stories WHERE id = ?",
            (clean_sid,),
        ).fetchone()
        if not row:
            raise SeniorStoryError(f"Story '{story_id}' not found.", status_code=404)
        if new_status == "approved" and not row["consent_given"]:
            raise SeniorStoryError(
                "Cannot approve a story whose author has not granted consent.",
                status_code=400,
            )

        with conn:
            conn.execute(
                """
                UPDATE senior_stories
                SET moderation_status = ?, moderated_by = ?, moderation_notes = ?,
                    moderated_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_status, clean_mod, clean_notes, now, now, clean_sid),
            )
            conn.execute(
                """
                INSERT INTO senior_story_moderation_logs (
                    id, story_id, action, previous_status, new_status, moderator_id, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"sml_{uuid.uuid4().hex[:12]}",
                    clean_sid,
                    new_status,
                    row["moderation_status"],
                    new_status,
                    clean_mod,
                    clean_notes,
                    now,
                ),
            )
        updated = conn.execute(
            "SELECT * FROM senior_stories WHERE id = ?",
            (clean_sid,),
        ).fetchone()
    finally:
        conn.close()

    return _serialize_story(updated, include_owner_fields=True)


def list_published_senior_stories(
    *,
    company: str = "",
    branch: str = "",
    graduation_year: Optional[Any] = None,
    query: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Lists strictly consented AND admin-approved stories, supporting filtering
    by company, branch, graduation year, and keyword, while scrubbing author
    identity/contact on anonymous stories.
    """
    conn = _get_db_connection(db_path)
    try:
        approved_rows = conn.execute(
            """
            SELECT * FROM senior_stories
            WHERE moderation_status = 'approved' AND consent_given = 1
            ORDER BY moderated_at DESC, created_at DESC
            """
        ).fetchall()
    finally:
        conn.close()

    all_published = [_serialize_story(r, include_owner_fields=False) for r in approved_rows]
    companies = sorted({s["company"] for s in all_published})
    branches = sorted({s["branch"] for s in all_published})
    years = sorted({s["graduation_year"] for s in all_published}, reverse=True)

    c_clean = _clean_text(company, MAX_SHORT_LEN).lower()
    b_clean = _clean_text(branch, 80).lower()
    y_filter = None
    if graduation_year is not None and str(graduation_year).strip() not in ("", "all"):
        y_filter = _parse_year(graduation_year)
    q_clean = " ".join(str(query or "").strip().lower().split())

    filtered: List[Dict[str, Any]] = []
    for st in all_published:
        if c_clean and c_clean != "all" and c_clean not in st["company"].lower():
            continue
        if b_clean and b_clean != "all" and st["branch"].lower() != b_clean:
            continue
        if y_filter is not None and st["graduation_year"] != y_filter:
            continue
        if q_clean:
            haystack = " ".join(
                [
                    st["company"],
                    st["role"],
                    st["branch"],
                    st["prep_timeline"],
                    st["mistakes_made"],
                    st["advice"],
                ]
            ).lower()
            if q_clean not in haystack:
                continue
        filtered.append(st)

    return {
        "stories": filtered,
        "total_published": len(all_published),
        "filtered_count": len(filtered),
        "filters": {
            "companies": companies,
            "branches": branches,
            "years": years,
        },
    }


def list_author_senior_stories(
    *,
    author_id: str,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clean_aid = _clean_text(author_id, 120)
    if not clean_aid:
        return []
    conn = _get_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM senior_stories
            WHERE author_id = ?
            ORDER BY updated_at DESC
            """,
            (clean_aid,),
        ).fetchall()
        return [_serialize_story(r, include_owner_fields=True) for r in rows]
    finally:
        conn.close()


def list_moderation_queue(
    *,
    actor_role: str,
    status_filter: str = "pending",
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    _require_admin(actor_role)
    clean_status = str(status_filter or "pending").strip().lower()
    conn = _get_db_connection(db_path)
    try:
        if clean_status in VALID_STATUSES:
            rows = conn.execute(
                """
                SELECT * FROM senior_stories
                WHERE moderation_status = ?
                ORDER BY created_at ASC
                """,
                (clean_status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM senior_stories ORDER BY created_at DESC"
            ).fetchall()
        return [_serialize_story(r, include_owner_fields=True) for r in rows]
    finally:
        conn.close()
