from __future__ import annotations

import copy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, MutableMapping, Optional, Sequence
import uuid

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "reference_check_guide.json"
_SESSION_STATE_KEY = "reference_check_private_state"


class ReferenceCheckError(Exception):
    """Raised when reference check inputs or persistence calls fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_reference_check_guide(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load and validate curated referee guidance and confirmation checklist items."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.is_file():
        raise ReferenceCheckError(
            f"Reference check guide data file not found: {target}",
            status_code=500,
        )

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReferenceCheckError(
            f"Failed to parse reference check guide data: {exc}",
            status_code=500,
        ) from exc

    disclaimer = str(raw.get("company_variation_disclaimer") or "").strip()
    if "vary" not in disclaimer.lower():
        raise ReferenceCheckError(
            "Reference check guide must explain that practices vary by company.",
            status_code=500,
        )

    sections = raw.get("guide_sections") or {}
    for required_key in ("choosing_referees", "asking_permission", "what_employers_ask"):
        if required_key not in sections or not (sections[required_key].get("points") or []):
            raise ReferenceCheckError(
                f"Guide section '{required_key}' is missing or empty.",
                status_code=500,
            )

    if not (raw.get("default_checklist") or []):
        raise ReferenceCheckError("Guide must define default_checklist items.", status_code=500)

    return copy.deepcopy(raw)


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reference_check_checklist_state (
            student_id TEXT PRIMARY KEY,
            checked_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS student_private_referees (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            referee_name TEXT NOT NULL,
            referee_title TEXT NOT NULL,
            relationship TEXT NOT NULL,
            contact_note TEXT NOT NULL DEFAULT '',
            target_role TEXT NOT NULL,
            target_company TEXT NOT NULL DEFAULT '',
            key_points TEXT NOT NULL,
            deadline TEXT NOT NULL,
            briefing_note TEXT NOT NULL,
            permission_confirmed INTEGER NOT NULL DEFAULT 0,
            briefing_sent INTEGER NOT NULL DEFAULT 0,
            check_completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_spr_student ON student_private_referees(student_id)"
    )
    conn.commit()
    return conn


def format_deadline_text(raw_deadline: str) -> str:
    """Format an ISO YYYY-MM-DD deadline cleanly or preserve trimmed freeform text."""
    cleaned = (raw_deadline or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        try:
            dt = datetime.strptime(cleaned, "%Y-%m-%d").date()
            return dt.strftime("%B %-d, %Y")
        except ValueError:
            return cleaned
    return cleaned


def normalize_key_points(raw_points: Any, target_role: str) -> List[str]:
    """Normalize bullet points entered as list or comma/newline-separated string."""
    items: List[str] = []
    if isinstance(raw_points, (list, tuple)):
        items = [str(x).strip(" -*\t\r\n") for x in raw_points if str(x).strip(" -*\t\r\n")]
    elif isinstance(raw_points, str):
        for chunk in re.split(r"[\n;]+", raw_points):
            stripped = chunk.strip(" -*\t\r")
            if stripped:
                items.append(stripped)

    if not items:
        items = [
            f"Hands-on technical and analytical problem-solving relevant to {target_role}",
            "Ownership, reliability, and clear communication when working toward deadlines",
        ]
    return items[:6]


def generate_referee_briefing_note(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Generate a concise briefing note for a referee from role, key points, and deadline."""
    if not isinstance(payload, dict):
        raise ReferenceCheckError("Invalid briefing note payload.")

    referee_name = str(payload.get("referee_name") or "").strip()
    if not referee_name:
        raise ReferenceCheckError("Referee name is required.")

    target_role = str(payload.get("target_role") or payload.get("role") or "").strip()
    if not target_role:
        raise ReferenceCheckError("Target role is required.")

    raw_deadline = str(payload.get("deadline") or "").strip()
    if not raw_deadline:
        raise ReferenceCheckError("Expected reference deadline is required.")

    target_company = str(payload.get("target_company") or payload.get("company") or "").strip()
    referee_title = str(payload.get("referee_title") or "").strip()
    relationship = str(payload.get("relationship") or "project / work collaboration").strip()
    student_name = str(payload.get("student_name") or "").strip() or "[Your Name]"

    key_points = normalize_key_points(payload.get("key_points"), target_role)
    deadline_display = format_deadline_text(raw_deadline)

    role_phrase = f"{target_role} at {target_company}" if target_company else target_role
    context_suffix = f" ({referee_title})" if referee_title else ""

    bullets_block = "\n".join(f"- {pt}" for pt in key_points)

    subject = f"Quick briefing for {role_phrase} reference check (by {deadline_display})"
    note = "\n\n".join(
        [
            f"Hi {referee_name}{context_suffix},",
            (
                f"Thank you again for agreeing to serve as a reference for my application for the "
                f"{role_phrase} role. To make it easy when their team reaches out, here is a quick "
                f"summary before the {deadline_display} deadline."
            ),
            (
                f"Context: You know my work from our {relationship}.\n"
                f"Key points that align well with {target_role}:\n{bullets_block}"
            ),
            (
                "What they may ask: Usually employers verify how we worked together, top strengths, "
                "reliability/teamwork, and areas of growth (exact steps vary by company)."
            ),
            (
                f"Please let me know if you need my updated resume or any project links ahead of "
                f"{deadline_display}. Thank you so much for your support!\n\nBest regards,\n{student_name}"
            ),
        ]
    )

    return {
        "subject": subject,
        "note": note,
        "referee_name": referee_name,
        "target_role": target_role,
        "target_company": target_company,
        "deadline": raw_deadline,
        "deadline_display": deadline_display,
        "key_points": key_points,
        "word_count": len([w for w in note.split() if w]),
    }


def _row_to_referee_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": str(row["id"]),
        "referee_name": str(row["referee_name"]),
        "referee_title": str(row["referee_title"]),
        "relationship": str(row["relationship"]),
        "contact_note": str(row["contact_note"]),
        "target_role": str(row["target_role"]),
        "target_company": str(row["target_company"]),
        "key_points": str(row["key_points"]),
        "deadline": str(row["deadline"]),
        "deadline_display": format_deadline_text(str(row["deadline"])),
        "briefing_note": str(row["briefing_note"]),
        "permission_confirmed": bool(row["permission_confirmed"]),
        "briefing_sent": bool(row["briefing_sent"]),
        "check_completed": bool(row["check_completed"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def _get_session_bucket(session_store: Optional[MutableMapping[str, Any]]) -> Dict[str, Any]:
    if session_store is None:
        return {"checked_ids": [], "referees": []}
    bucket = session_store.get(_SESSION_STATE_KEY)
    if not isinstance(bucket, dict):
        bucket = {"checked_ids": [], "referees": []}
        session_store[_SESSION_STATE_KEY] = bucket
    if not isinstance(bucket.get("checked_ids"), list):
        bucket["checked_ids"] = []
    if not isinstance(bucket.get("referees"), list):
        bucket["referees"] = []
    return bucket


def get_reference_check_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Load curated guide + student-private checklist progress and saved referees."""
    guide = load_reference_check_guide(data_path=data_path)
    valid_ids = {item["id"] for item in guide["default_checklist"]}

    checked_raw: List[str] = []
    referees: List[Dict[str, Any]] = []

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            c_row = conn.execute(
                "SELECT checked_json FROM reference_check_checklist_state WHERE student_id = ?",
                (owner,),
            ).fetchone()
            if c_row:
                try:
                    parsed = json.loads(c_row["checked_json"] or "[]")
                    if isinstance(parsed, list):
                        checked_raw = parsed
                except Exception:
                    checked_raw = []

            r_rows = conn.execute(
                "SELECT * FROM student_private_referees WHERE student_id = ? ORDER BY created_at DESC",
                (owner,),
            ).fetchall()
            referees = [_row_to_referee_dict(r) for r in r_rows]
        finally:
            conn.close()
    elif session_store is not None:
        bucket = _get_session_bucket(session_store)
        checked_raw = list(bucket.get("checked_ids") or [])
        referees = copy.deepcopy(list(bucket.get("referees") or []))

    clean_checked = sorted({str(cid) for cid in checked_raw if str(cid) in valid_ids})
    checklist = [
        {**item, "checked": item["id"] in clean_checked}
        for item in guide["default_checklist"]
    ]
    total_count = len(checklist)
    checked_count = sum(1 for item in checklist if item["checked"])

    return {
        "guide": guide,
        "checklist": checklist,
        "checked_ids": clean_checked,
        "checked_count": checked_count,
        "total_count": total_count,
        "completion_pct": round((checked_count / max(1, total_count)) * 100.0, 1),
        "referees": referees,
        "privacy_notice": (
            "Private to your account/session. Referee names, contact notes, and confirmation status "
            "are never visible to other students or shared automatically."
        ),
    }


def save_reference_checklist_progress(
    *,
    checked_ids: Sequence[str],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist ticked checklist item IDs privately for the student/session."""
    if not isinstance(checked_ids, (list, tuple)):
        raise ReferenceCheckError("checked_ids must be a list.")

    guide = load_reference_check_guide(data_path=data_path)
    valid_ids = {item["id"] for item in guide["default_checklist"]}
    clean_checked = sorted({str(cid) for cid in checked_ids if str(cid) in valid_ids})

    owner = str(student_id or "").strip()
    now_iso = utc_now_iso()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO reference_check_checklist_state (student_id, checked_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    checked_json = excluded.checked_json,
                    updated_at = excluded.updated_at
                """,
                (owner, json.dumps(clean_checked), now_iso),
            )
            conn.commit()
        finally:
            conn.close()
    elif session_store is not None:
        bucket = _get_session_bucket(session_store)
        bucket["checked_ids"] = clean_checked
        session_store[_SESSION_STATE_KEY] = bucket

    return get_reference_check_state(
        student_id=student_id,
        session_store=session_store,
        data_path=data_path,
        db_path=db_path,
    )


def save_private_referee(
    *,
    payload: Dict[str, Any],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a private referee entry with generated briefing note for the current student."""
    briefing = generate_referee_briefing_note(payload)
    ref_id = uuid.uuid4().hex[:16]
    now_iso = utc_now_iso()

    entry = {
        "id": ref_id,
        "referee_name": briefing["referee_name"],
        "referee_title": str(payload.get("referee_title") or "").strip(),
        "relationship": str(payload.get("relationship") or "internship_manager").strip(),
        "contact_note": str(payload.get("contact_note") or "").strip(),
        "target_role": briefing["target_role"],
        "target_company": briefing["target_company"],
        "key_points": "\n".join(briefing["key_points"]),
        "deadline": briefing["deadline"],
        "deadline_display": briefing["deadline_display"],
        "briefing_note": briefing["note"],
        "permission_confirmed": bool(payload.get("permission_confirmed", False)),
        "briefing_sent": bool(payload.get("briefing_sent", False)),
        "check_completed": bool(payload.get("check_completed", False)),
        "created_at": now_iso,
        "updated_at": now_iso,
    }

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO student_private_referees (
                    id, student_id, referee_name, referee_title, relationship, contact_note,
                    target_role, target_company, key_points, deadline, briefing_note,
                    permission_confirmed, briefing_sent, check_completed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry["id"],
                    owner,
                    entry["referee_name"],
                    entry["referee_title"],
                    entry["relationship"],
                    entry["contact_note"],
                    entry["target_role"],
                    entry["target_company"],
                    entry["key_points"],
                    entry["deadline"],
                    entry["briefing_note"],
                    int(entry["permission_confirmed"]),
                    int(entry["briefing_sent"]),
                    int(entry["check_completed"]),
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    elif session_store is not None:
        bucket = _get_session_bucket(session_store)
        bucket["referees"].insert(0, entry)
        session_store[_SESSION_STATE_KEY] = bucket

    state = get_reference_check_state(
        student_id=student_id,
        session_store=session_store,
        data_path=data_path,
        db_path=db_path,
    )
    return {"entry": entry, "state": state}


def update_private_referee_status(
    *,
    referee_id: str,
    updates: Dict[str, Any],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Update confirmation flags on a private referee strictly owned by the student."""
    if not isinstance(updates, dict):
        raise ReferenceCheckError("Invalid status update payload.")

    allowed_flags = ("permission_confirmed", "briefing_sent", "check_completed")
    now_iso = utc_now_iso()
    owner = str(student_id or "").strip()

    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            existing = conn.execute(
                "SELECT id FROM student_private_referees WHERE id = ? AND student_id = ?",
                (referee_id, owner),
            ).fetchone()
            if not existing:
                raise ReferenceCheckError("Referee entry not found.", status_code=404)

            set_clauses = []
            params: List[Any] = []
            for key in allowed_flags:
                if key in updates:
                    set_clauses.append(f"{key} = ?")
                    params.append(int(bool(updates[key])))
            if not set_clauses:
                raise ReferenceCheckError("No valid status fields supplied.")
            set_clauses.append("updated_at = ?")
            params.extend([now_iso, referee_id, owner])

            conn.execute(
                f"UPDATE student_private_referees SET {', '.join(set_clauses)} WHERE id = ? AND student_id = ?",
                params,
            )
            conn.commit()
        finally:
            conn.close()
    elif session_store is not None:
        bucket = _get_session_bucket(session_store)
        found = None
        for item in bucket["referees"]:
            if item.get("id") == referee_id:
                found = item
                break
        if found is None:
            raise ReferenceCheckError("Referee entry not found.", status_code=404)
        for key in allowed_flags:
            if key in updates:
                found[key] = bool(updates[key])
        found["updated_at"] = now_iso
        session_store[_SESSION_STATE_KEY] = bucket
    else:
        raise ReferenceCheckError("Referee entry not found.", status_code=404)

    return get_reference_check_state(
        student_id=student_id,
        session_store=session_store,
        data_path=data_path,
        db_path=db_path,
    )


def delete_private_referee(
    *,
    referee_id: str,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Delete a private referee strictly owned by the current student/session."""
    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.execute(
                "DELETE FROM student_private_referees WHERE id = ? AND student_id = ?",
                (referee_id, owner),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise ReferenceCheckError("Referee entry not found.", status_code=404)
        finally:
            conn.close()
    elif session_store is not None:
        bucket = _get_session_bucket(session_store)
        before_len = len(bucket["referees"])
        bucket["referees"] = [r for r in bucket["referees"] if r.get("id") != referee_id]
        if len(bucket["referees"]) == before_len:
            raise ReferenceCheckError("Referee entry not found.", status_code=404)
        session_store[_SESSION_STATE_KEY] = bucket
    else:
        raise ReferenceCheckError("Referee entry not found.", status_code=404)

    return get_reference_check_state(
        student_id=student_id,
        session_store=session_store,
        data_path=data_path,
        db_path=db_path,
    )
