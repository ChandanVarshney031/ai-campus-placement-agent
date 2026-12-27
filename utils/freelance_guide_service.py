"""
Freelance & Side-Project Resume Experience Guide Service (#2434)
=================================================================
Loads structured freelance playbook content, worked resume template examples,
anti-scam / unpaid-test-work safety checklists from
`data/freelance_experience_guide.json`, builds formatted resume entries from
student inputs, and persists optional safety checklist state.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, MutableMapping, Optional, Sequence

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "freelance_experience_guide.json"
GUIDE_ROUTE_PATH = "/freelance-guide"
_SESSION_CHECKLIST_KEY = "freelance_safety_checklist_checked"


class FreelanceGuideError(Exception):
    """Raised when freelance guide data or user input validation fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _clean_text(value: Any, max_len: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    return cleaned[:max_len]


def load_freelance_guide(
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Loads and validates `data/freelance_experience_guide.json`."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.is_file():
        raise FreelanceGuideError(f"Freelance guide data file not found: {target}", status_code=500)

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FreelanceGuideError(f"Failed to parse freelance guide data: {exc}", status_code=500) from exc

    last_reviewed = str(raw.get("last_reviewed") or "").strip()
    try:
        date.fromisoformat(last_reviewed)
    except ValueError as exc:
        raise FreelanceGuideError(f"Invalid last_reviewed date: {last_reviewed!r}", status_code=500) from exc

    sections = raw.get("guide_sections") or []
    section_ids = {str(s.get("id") or "") for s in sections}
    required_sections = {"finding_clients", "pricing", "contracts", "delivery"}
    if not required_sections.issubset(section_ids):
        raise FreelanceGuideError(
            "guide_sections must include finding_clients, pricing, contracts, and delivery.",
            status_code=500,
        )

    tpl = raw.get("resume_template") or {}
    worked = tpl.get("worked_example") or {}
    if not tpl.get("entry_header_format") or not worked.get("role_header") or not worked.get("after_strong_bullets"):
        raise FreelanceGuideError(
            "resume_template must include entry_header_format and a complete worked_example.",
            status_code=500,
        )

    checklist = raw.get("safety_checklist") or []
    if len(checklist) < 4:
        raise FreelanceGuideError("safety_checklist must contain at least 4 checklist items.", status_code=500)

    return copy.deepcopy(raw)


def format_freelance_resume_entry(
    *,
    role_title: str,
    client_context: str,
    duration: str,
    deliverable: str,
    tech_stack: str = "",
    outcome: str = "",
    action_verb: str = "Built",
) -> Dict[str, Any]:
    """Formats a structured freelance/side-project resume header and bullet."""
    clean_role = _clean_text(role_title, 90)
    clean_client = _clean_text(client_context, 90)
    clean_duration = _clean_text(duration, 60)
    clean_deliverable = _clean_text(deliverable, 160)
    clean_stack = _clean_text(tech_stack, 100)
    clean_outcome = _clean_text(outcome, 160)
    clean_verb = _clean_text(action_verb, 30) or "Built"

    if not clean_role or not clean_client or not clean_deliverable:
        raise FreelanceGuideError(
            "role_title, client_context, and deliverable are required.",
            status_code=400,
        )

    header = f"{clean_role} (Freelance) | {clean_client}"
    if clean_duration:
        header = f"{header} | {clean_duration}"

    stack_clause = f" ({clean_stack})" if clean_stack else ""
    if clean_outcome:
        bullet = f"{clean_verb} {clean_deliverable}{stack_clause}, {clean_outcome.rstrip('.')}."
    else:
        bullet = f"{clean_verb} {clean_deliverable}{stack_clause} with clear documentation and client handover."

    return {
        "header": header,
        "bullet": bullet,
        "formatted_block": f"{header}\n- {bullet}",
        "has_verified_outcome": bool(clean_outcome),
    }


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS freelance_safety_checklist_progress (
            student_id TEXT PRIMARY KEY,
            checked_ids_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def get_safety_checklist_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
    data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    guide = data if data is not None else load_freelance_guide()
    valid_ids = {item["id"] for item in guide["safety_checklist"]}

    checked_ids: List[str] = []
    if student_id:
        conn = _get_db_connection(db_path)
        try:
            row = conn.execute(
                "SELECT checked_ids_json FROM freelance_safety_checklist_progress WHERE student_id = ?",
                (student_id,),
            ).fetchone()
            if row:
                parsed = json.loads(row["checked_ids_json"] or "[]")
                if isinstance(parsed, list):
                    checked_ids = [str(cid) for cid in parsed if str(cid) in valid_ids]
        except Exception:
            checked_ids = []
        finally:
            conn.close()
    elif session_store is not None:
        raw = session_store.get(_SESSION_CHECKLIST_KEY) or []
        if isinstance(raw, list):
            checked_ids = [str(cid) for cid in raw if str(cid) in valid_ids]

    checked_set = set(checked_ids)
    items = [
        {**item, "checked": item["id"] in checked_set}
        for item in guide["safety_checklist"]
    ]
    return {
        "guide": guide,
        "safety_checklist": items,
        "checked_ids": checked_ids,
        "completed_count": len(checked_ids),
        "total_count": len(items),
    }


def save_safety_checklist_progress(
    *,
    checked_ids: Sequence[str],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    guide = load_freelance_guide()
    valid_ids = {item["id"] for item in guide["safety_checklist"]}
    if not isinstance(checked_ids, (list, tuple, set)):
        raise FreelanceGuideError("checked_ids must be a list of checklist item IDs.", status_code=400)

    cleaned: List[str] = []
    for raw_id in checked_ids:
        cid = str(raw_id or "").strip()
        if cid in valid_ids and cid not in cleaned:
            cleaned.append(cid)

    if student_id:
        conn = _get_db_connection(db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO freelance_safety_checklist_progress (student_id, checked_ids_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(student_id) DO UPDATE SET
                        checked_ids_json = excluded.checked_ids_json,
                        updated_at = excluded.updated_at
                    """,
                    (student_id, json.dumps(cleaned), utc_now_iso()),
                )
        finally:
            conn.close()

    if session_store is not None:
        session_store[_SESSION_CHECKLIST_KEY] = list(cleaned)

    return get_safety_checklist_state(
        student_id=student_id,
        session_store=session_store,
        db_path=db_path,
        data=guide,
    )
