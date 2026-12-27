"""
Post-Offer Safety & Revocation Prevention Service (#2380)
=========================================================
Serves curated Do/Don't guidance (documents, communication, social media,
other offers, notice periods) and typical background verification (BGV)
reminders, adapts checklist deadlines dynamically to the student's joining date,
and persists ticked checklist progress without affecting existing offer modules.
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, MutableMapping, Optional, Sequence

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "offer_revocation_safety_guide.json"
_SESSION_PROGRESS_KEY = "offer_safety_progress"


class OfferSafetyError(Exception):
    """Raised when offer safety data or joining-date input fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_offer_safety_guide(
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Loads and validates the curated post-offer safety and BGV guide."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.is_file():
        raise OfferSafetyError(f"Offer safety data file not found: {target}", status_code=500)

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OfferSafetyError(f"Failed to parse offer safety data: {exc}", status_code=500) from exc

    last_reviewed = str(raw.get("last_reviewed") or "").strip()
    try:
        date.fromisoformat(last_reviewed)
    except ValueError as exc:
        raise OfferSafetyError(f"Invalid last_reviewed date: {last_reviewed!r}", status_code=500) from exc

    if not str(raw.get("company_variation_disclaimer") or "").strip():
        raise OfferSafetyError("Guide must define a company_variation_disclaimer.", status_code=500)

    categories = raw.get("categories") or []
    cat_ids = {str(c.get("id") or "") for c in categories}
    required_cats = {"documents", "communication", "social_media", "other_offers", "notice_periods"}
    if not required_cats.issubset(cat_ids):
        raise OfferSafetyError("Guide categories must cover all five offer-safety topics.", status_code=500)

    for cat in categories:
        if not cat.get("do_list") or not cat.get("dont_list"):
            raise OfferSafetyError(f"Category {cat.get('id')!r} must include do_list and dont_list.", status_code=500)

    if not (raw.get("bgv_reminders") or []):
        raise OfferSafetyError("Guide must include bgv_reminders.", status_code=500)
    if not (raw.get("checklist") or []):
        raise OfferSafetyError("Guide must include checklist items.", status_code=500)

    return copy.deepcopy(raw)


def normalize_joining_date(raw_date: Optional[str]) -> str:
    """Validates an optional ISO YYYY-MM-DD joining date, returning '' when empty."""
    cleaned = str(raw_date or "").strip()
    if not cleaned:
        return ""
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise OfferSafetyError("Joining date must use YYYY-MM-DD format (e.g. 2027-06-15).") from exc
    return parsed.isoformat()


def build_adapted_checklist(
    checklist_items: Sequence[Dict[str, Any]],
    checked_ids: Sequence[str],
    joining_date_str: str = "",
) -> List[Dict[str, Any]]:
    """
    Computes exact target due dates relative to `joining_date_str` for each
    checklist item and attaches checked state.
    """
    joining_dt = date.fromisoformat(joining_date_str) if joining_date_str else None
    checked_set = {str(cid).strip() for cid in checked_ids}

    adapted: List[Dict[str, Any]] = []
    for item in checklist_items:
        days_before = max(0, int(item.get("days_before_joining") or 0))
        if joining_dt is not None:
            due_dt = joining_dt - timedelta(days=days_before)
            due_iso = due_dt.isoformat()
            due_display = due_dt.strftime("%d %b %Y")
        else:
            due_iso = None
            due_display = "Set joining date"

        relative_label = (
            "Joining Day"
            if days_before == 0
            else f"{days_before} day{'s' if days_before != 1 else ''} before joining"
        )
        adapted.append(
            {
                **item,
                "days_before_joining": days_before,
                "relative_label": relative_label,
                "due_date": due_iso,
                "due_date_display": due_display,
                "checked": item["id"] in checked_set,
            }
        )

    return adapted


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS offer_safety_progress (
            student_id TEXT PRIMARY KEY,
            joining_date TEXT NOT NULL DEFAULT '',
            checked_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def get_offer_safety_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Loads persisted joining date and ticked checklist progress with adapted dates."""
    guide = load_offer_safety_guide(data_path=data_path)
    valid_ids = {item["id"] for item in guide["checklist"]}

    joining_date = ""
    checked_raw: List[str] = []

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            row = conn.execute(
                "SELECT joining_date, checked_json FROM offer_safety_progress WHERE student_id = ?",
                (owner,),
            ).fetchone()
            if row:
                joining_date = str(row["joining_date"] or "")
                try:
                    parsed = json.loads(row["checked_json"] or "[]")
                    if isinstance(parsed, list):
                        checked_raw = parsed
                except Exception:
                    checked_raw = []
        finally:
            conn.close()
    elif session_store is not None and isinstance(session_store.get(_SESSION_PROGRESS_KEY), dict):
        saved = session_store[_SESSION_PROGRESS_KEY]
        joining_date = str(saved.get("joining_date") or "")
        checked_raw = list(saved.get("checked_ids") or [])

    if joining_date:
        joining_date = normalize_joining_date(joining_date)

    clean_checked = sorted({str(cid) for cid in checked_raw if str(cid) in valid_ids})
    adapted_checklist = build_adapted_checklist(
        guide["checklist"],
        clean_checked,
        joining_date_str=joining_date,
    )
    checked_count = sum(1 for item in adapted_checklist if item["checked"])
    total_count = len(adapted_checklist)

    return {
        "guide": guide,
        "joining_date": joining_date,
        "checklist": adapted_checklist,
        "checked_ids": clean_checked,
        "checked_count": checked_count,
        "total_count": total_count,
        "completion_pct": round((checked_count / max(1, total_count)) * 100.0, 1),
    }


def save_offer_safety_progress(
    *,
    checked_ids: Optional[Sequence[str]] = None,
    joining_date: Optional[str] = None,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data_path: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Saves joining date and/or ticked checklist items across sessions."""
    current = get_offer_safety_state(
        student_id=student_id,
        session_store=session_store,
        data_path=data_path,
        db_path=db_path,
    )
    valid_ids = {item["id"] for item in current["guide"]["checklist"]}

    next_date = (
        normalize_joining_date(joining_date)
        if joining_date is not None
        else current["joining_date"]
    )
    if checked_ids is not None:
        if not isinstance(checked_ids, (list, tuple)):
            raise OfferSafetyError("checked_ids must be a list.")
        next_checked = sorted({str(cid).strip() for cid in checked_ids if str(cid).strip() in valid_ids})
    else:
        next_checked = list(current["checked_ids"])

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO offer_safety_progress (student_id, joining_date, checked_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    joining_date = excluded.joining_date,
                    checked_json = excluded.checked_json,
                    updated_at = excluded.updated_at
                """,
                (owner, next_date, json.dumps(next_checked), utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None:
        session_store[_SESSION_PROGRESS_KEY] = {
            "joining_date": next_date,
            "checked_ids": next_checked,
        }

    return get_offer_safety_state(
        student_id=student_id,
        session_store=session_store,
        data_path=data_path,
        db_path=db_path,
    )
