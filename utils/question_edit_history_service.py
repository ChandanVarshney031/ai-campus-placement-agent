"""
Question Bank Edit History, Soft-Disable & Restore Service (#2722).

Provides persistent, auditable version control for interview questions stored
in `data/interview_questions.json` without deleting historical records:
- Admins can edit question text, category, difficulty, roles, tags, answer
  outline, and key takeaway; every edit records `before` and `after` values,
  the admin actor, timestamp, and reason.
- Admins can disable a question without deleting it so it is excluded from
  student practice while remaining inspectable in history.
- Admins can restore a previously disabled question or roll back to any
  historical version snapshot.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db_connection

EDITABLE_QUESTION_FIELDS = (
    "question",
    "category",
    "difficulty",
    "roles",
    "tags",
    "short_answer_outline",
    "key_takeaway",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_question_edit_tables(conn: sqlite3.Connection) -> None:
    """Creates `question_bank_state` and `question_edit_history` tables and indices."""
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_bank_state (
            question_id TEXT PRIMARY KEY,
            is_enabled INTEGER NOT NULL DEFAULT 1,
            current_version INTEGER NOT NULL DEFAULT 1,
            question_json TEXT NOT NULL,
            updated_by TEXT,
            updated_at TEXT NOT NULL
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qbs_enabled ON question_bank_state(is_enabled)"
    )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS question_edit_history (
            id TEXT PRIMARY KEY,
            question_id TEXT NOT NULL,
            version_number INTEGER NOT NULL,
            action TEXT NOT NULL,
            admin_id TEXT NOT NULL,
            reason TEXT,
            before_text TEXT NOT NULL,
            after_text TEXT NOT NULL,
            before_json TEXT NOT NULL,
            after_json TEXT NOT NULL,
            restored_from_version INTEGER,
            edited_at TEXT NOT NULL
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qeh_qid_ver "
        "ON question_edit_history(question_id, version_number DESC)"
    )
    conn.commit()


def _extract_snapshot(raw: Dict[str, Any], question_id: str) -> Dict[str, Any]:
    snap: Dict[str, Any] = {"id": question_id}
    snap["question"] = str(raw.get("question") or "").strip()
    snap["category"] = str(raw.get("category") or "technical").strip().lower()
    snap["difficulty"] = str(raw.get("difficulty") or "Medium").strip().capitalize()
    for list_field in ("roles", "tags", "short_answer_outline"):
        val = raw.get(list_field)
        if isinstance(val, list):
            snap[list_field] = [str(x).strip() for x in val if str(x).strip()]
        elif isinstance(val, str):
            snap[list_field] = [x.strip() for x in val.splitlines() if x.strip()]
        else:
            snap[list_field] = []
    snap["key_takeaway"] = str(raw.get("key_takeaway") or "").strip()
    if "is_enabled" in raw:
        snap["is_enabled"] = bool(raw["is_enabled"])
    return snap


def _lookup_base_question(
    question_id: str,
    base_question: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if isinstance(base_question, dict):
        return dict(base_question)
    from utils.question_bank_service import question_bank_service

    raw_list = question_bank_service._load_raw_questions()
    for item in raw_list:
        if item.get("id") == question_id:
            return dict(item)
    return None


def _ensure_baseline_if_missing(
    conn: sqlite3.Connection,
    question_id: str,
    base_question: Optional[Dict[str, Any]],
    admin_id: str,
) -> Dict[str, Any]:
    ensure_question_edit_tables(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM question_bank_state WHERE question_id = ?", (question_id,))
    row = cursor.fetchone()
    if row:
        state_snap = json.loads(row["question_json"])
        state_snap["is_enabled"] = bool(row["is_enabled"])
        return {
            "snapshot": state_snap,
            "is_enabled": bool(row["is_enabled"]),
            "current_version": int(row["current_version"] or 1),
        }

    resolved = _lookup_base_question(question_id, base_question=base_question)
    if not resolved:
        raise ValueError(f"Question '{question_id}' was not found.")

    snap = _extract_snapshot(resolved, question_id)
    snap["is_enabled"] = True
    now_iso = _utc_now_iso()

    cursor.execute("""
        INSERT INTO question_bank_state (
            question_id, is_enabled, current_version, question_json, updated_by, updated_at
        ) VALUES (?, 1, 1, ?, ?, ?)
    """, (question_id, json.dumps(snap), admin_id, now_iso))

    cursor.execute("""
        INSERT INTO question_edit_history (
            id, question_id, version_number, action, admin_id, reason,
            before_text, after_text, before_json, after_json, restored_from_version, edited_at
        ) VALUES (?, ?, 1, 'baseline', ?, ?, ?, ?, ?, ?, NULL, ?)
    """, (
        str(uuid.uuid4()),
        question_id,
        admin_id,
        "Initial baseline question from question bank",
        snap["question"],
        snap["question"],
        json.dumps(snap),
        json.dumps(snap),
        now_iso,
    ))
    conn.commit()
    return {"snapshot": snap, "is_enabled": True, "current_version": 1}


def _append_history(
    conn: sqlite3.Connection,
    question_id: str,
    action: str,
    admin_id: str,
    reason: str,
    before_snap: Dict[str, Any],
    after_snap: Dict[str, Any],
    restored_from_version: Optional[int] = None,
) -> Dict[str, Any]:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COALESCE(MAX(version_number), 0) FROM question_edit_history WHERE question_id = ?",
        (question_id,),
    )
    row = cursor.fetchone()
    next_ver = int(row[0] or 0) + 1
    entry_id = str(uuid.uuid4())
    now_iso = _utc_now_iso()

    before_text = str(before_snap.get("question") or "")
    after_text = str(after_snap.get("question") or "")

    cursor.execute("""
        INSERT INTO question_edit_history (
            id, question_id, version_number, action, admin_id, reason,
            before_text, after_text, before_json, after_json, restored_from_version, edited_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        entry_id,
        question_id,
        next_ver,
        action,
        admin_id,
        reason,
        before_text,
        after_text,
        json.dumps(before_snap),
        json.dumps(after_snap),
        restored_from_version,
        now_iso,
    ))

    enabled_int = 1 if after_snap.get("is_enabled", True) else 0
    cursor.execute("""
        UPDATE question_bank_state
        SET is_enabled = ?,
            current_version = ?,
            question_json = ?,
            updated_by = ?,
            updated_at = ?
        WHERE question_id = ?
    """, (
        enabled_int,
        next_ver,
        json.dumps(after_snap),
        admin_id,
        now_iso,
        question_id,
    ))
    conn.commit()

    cursor.execute("SELECT * FROM question_edit_history WHERE id = ?", (entry_id,))
    return _format_history_row(cursor.fetchone())


def _format_history_row(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    try:
        d["before"] = json.loads(d.get("before_json") or "{}")
    except Exception:
        d["before"] = {}
    try:
        d["after"] = json.loads(d.get("after_json") or "{}")
    except Exception:
        d["after"] = {}
    return d


def edit_question(
    question_id: str,
    updates: Dict[str, Any],
    admin_id: str,
    reason: str = "",
    base_question: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Edits fields of a question and records a before/after history entry."""
    clean_admin = (admin_id or "").strip() or "admin"
    clean_reason = (reason or "").strip() or "Admin question edit"

    with get_db_connection() as conn:
        state = _ensure_baseline_if_missing(conn, question_id, base_question, clean_admin)
        before_snap = dict(state["snapshot"])
        after_snap = dict(before_snap)

        changed = False
        for field in EDITABLE_QUESTION_FIELDS:
            if field in updates and updates[field] is not None:
                if field == "question":
                    val = str(updates[field]).strip()
                    if not val:
                        raise ValueError("Question text cannot be empty.")
                    if val != after_snap.get(field):
                        after_snap[field] = val
                        changed = True
                elif field in ("roles", "tags", "short_answer_outline"):
                    raw_val = updates[field]
                    if isinstance(raw_val, list):
                        val_list = [str(x).strip() for x in raw_val if str(x).strip()]
                    elif isinstance(raw_val, str):
                        sep = "\n" if field == "short_answer_outline" else ","
                        val_list = [x.strip() for x in raw_val.split(sep) if x.strip()]
                    else:
                        val_list = []
                    if val_list != after_snap.get(field):
                        after_snap[field] = val_list
                        changed = True
                elif field == "category":
                    val = str(updates[field]).strip().lower()
                    if val and val != after_snap.get(field):
                        after_snap[field] = val
                        changed = True
                elif field == "difficulty":
                    val = str(updates[field]).strip().capitalize()
                    if val and val != after_snap.get(field):
                        after_snap[field] = val
                        changed = True
                else:
                    val = str(updates[field]).strip()
                    if val != after_snap.get(field):
                        after_snap[field] = val
                        changed = True

        if not changed:
            raise ValueError("No changes were supplied for the question.")

        entry = _append_history(
            conn=conn,
            question_id=question_id,
            action="edit",
            admin_id=clean_admin,
            reason=clean_reason,
            before_snap=before_snap,
            after_snap=after_snap,
        )

    return {"question": after_snap, "history_entry": entry}


def disable_question(
    question_id: str,
    admin_id: str,
    reason: str = "",
    base_question: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Soft-disables a question so it is hidden from practice while keeping all history."""
    clean_admin = (admin_id or "").strip() or "admin"
    clean_reason = (reason or "").strip() or "Disabled by admin"

    with get_db_connection() as conn:
        state = _ensure_baseline_if_missing(conn, question_id, base_question, clean_admin)
        before_snap = dict(state["snapshot"])
        after_snap = dict(before_snap)
        after_snap["is_enabled"] = False

        entry = _append_history(
            conn=conn,
            question_id=question_id,
            action="disable",
            admin_id=clean_admin,
            reason=clean_reason,
            before_snap=before_snap,
            after_snap=after_snap,
        )

    return {"question": after_snap, "history_entry": entry}


def restore_question(
    question_id: str,
    target_version: Optional[int] = None,
    admin_id: str = "admin",
    reason: str = "",
    base_question: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Restores a disabled question back to active status or restores a specific
    historical version (`target_version`), logging before/after values.
    """
    clean_admin = (admin_id or "").strip() or "admin"

    with get_db_connection() as conn:
        state = _ensure_baseline_if_missing(conn, question_id, base_question, clean_admin)
        before_snap = dict(state["snapshot"])
        cursor = conn.cursor()

        restored_from: Optional[int] = None
        if target_version is not None:
            cursor.execute(
                "SELECT * FROM question_edit_history WHERE question_id = ? AND version_number = ?",
                (question_id, int(target_version)),
            )
            ver_row = cursor.fetchone()
            if not ver_row:
                raise ValueError(f"Version v{target_version} for question '{question_id}' was not found.")
            target_snap = json.loads(ver_row["after_json"] or "{}")
            after_snap = dict(target_snap)
            after_snap["is_enabled"] = True
            restored_from = int(target_version)
            clean_reason = (reason or "").strip() or f"Restored version v{restored_from}"
        else:
            after_snap = dict(before_snap)
            after_snap["is_enabled"] = True
            clean_reason = (reason or "").strip() or "Re-enabled question in practice bank"

        entry = _append_history(
            conn=conn,
            question_id=question_id,
            action="restore",
            admin_id=clean_admin,
            reason=clean_reason,
            before_snap=before_snap,
            after_snap=after_snap,
            restored_from_version=restored_from,
        )

    return {"question": after_snap, "history_entry": entry, "restored_from_version": restored_from}


def get_question_history(question_id: str) -> List[Dict[str, Any]]:
    """Returns ordered edit history (newest first) for a question, even when disabled."""
    try:
        with get_db_connection() as conn:
            ensure_question_edit_tables(conn)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM question_edit_history WHERE question_id = ? ORDER BY version_number DESC",
                (question_id,),
            )
            return [_format_history_row(r) for r in cursor.fetchall()]
    except Exception:
        return []


def get_question_history_counts() -> Dict[str, int]:
    """Returns edit history entry counts keyed by question_id in one query."""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='question_edit_history'"
            )
            if not cursor.fetchone():
                return {}
            cursor.execute(
                "SELECT question_id, COUNT(*) AS cnt FROM question_edit_history GROUP BY question_id"
            )
            return {str(row["question_id"]): int(row["cnt"] or 0) for row in cursor.fetchall()}
    except Exception:
        return {}


def get_all_question_state_overrides() -> Dict[str, Dict[str, Any]]:
    """Returns persisted edits/disable flags keyed by `question_id`."""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='question_bank_state'"
            )
            if not cursor.fetchone():
                return {}
            cursor.execute("SELECT question_id, is_enabled, current_version, question_json, updated_at, updated_by FROM question_bank_state")
            overrides: Dict[str, Dict[str, Any]] = {}
            for row in cursor.fetchall():
                qid = str(row["question_id"])
                snap = json.loads(row["question_json"] or "{}")
                snap["id"] = qid
                snap["is_enabled"] = bool(row["is_enabled"])
                snap["current_version"] = int(row["current_version"] or 1)
                snap["updated_at"] = row["updated_at"]
                snap["updated_by"] = row["updated_by"]
                overrides[qid] = snap
            return overrides
    except Exception:
        return {}
