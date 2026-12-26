"""
LinkedIn Profile Photo & Banner Guidelines Service (#2721)
=========================================================
Loads curated text-based visual guidelines and checklists from
`data/linkedin_visual_guide.json` (with a `last_reviewed` date) and persists
each student's ticked checklist progress without requiring any image uploads.
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, MutableMapping, Optional

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FILE_PATH = PROJECT_ROOT / "data" / "linkedin_visual_guide.json"


class LinkedInVisualGuideDataError(ValueError):
    """Raised when `data/linkedin_visual_guide.json` is missing or malformed."""


def load_linkedin_visual_guide(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads and validates the curated LinkedIn photo & banner guide JSON dataset."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.exists():
        raise LinkedInVisualGuideDataError(f"Guide data file not found at {target}")

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise LinkedInVisualGuideDataError(f"Invalid JSON in {target}: {exc}") from exc

    if not isinstance(payload, dict):
        raise LinkedInVisualGuideDataError("LinkedIn visual guide data must be a JSON object.")

    last_reviewed = str(payload.get("last_reviewed") or "").strip()
    if not last_reviewed:
        raise LinkedInVisualGuideDataError("Missing required 'last_reviewed' date in guide data.")

    sections = payload.get("sections") or []
    checklist = payload.get("checklist") or []
    if len(sections) < 4 or not checklist:
        raise LinkedInVisualGuideDataError("Guide data must include 4 sections and checklist items.")

    result = copy.deepcopy(payload)
    result["requires_image_upload"] = False
    return result


def _ensure_checklist_table(cursor: sqlite3.Cursor) -> None:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS linkedin_visual_checklists (
            student_id TEXT PRIMARY KEY,
            checked_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def get_linkedin_visual_checklist_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Loads persisted photo & banner checklist progress from SQLite or session fallback."""
    dataset = data or load_linkedin_visual_guide()
    valid_ids = {item["id"] for item in dataset["checklist"]}

    checked_raw: List[str] = []
    if student_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.cursor()
            _ensure_checklist_table(cur)
            row = cur.execute(
                "SELECT checked_json FROM linkedin_visual_checklists WHERE student_id = ?",
                (str(student_id).strip(),),
            ).fetchone()
            if row:
                parsed = json.loads(row["checked_json"] or "[]")
                if isinstance(parsed, list):
                    checked_raw = parsed
        finally:
            conn.close()
    elif session_store is not None:
        checked_raw = list(session_store.get("linkedin_visual_checked") or [])

    checked_set = {str(cid) for cid in checked_raw if str(cid) in valid_ids}
    items = [
        {**item, "checked": item["id"] in checked_set}
        for item in dataset["checklist"]
    ]
    checked_count = sum(1 for it in items if it["checked"])
    total_count = len(items)

    return {
        "checklist": items,
        "checked_ids": sorted(checked_set),
        "checked_count": checked_count,
        "total_count": total_count,
        "completion_pct": round((checked_count / max(1, total_count)) * 100.0, 1),
    }


def save_linkedin_visual_checklist_progress(
    checked_ids: List[str],
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persists ticked photo & banner checklist items across requests/sessions."""
    dataset = data or load_linkedin_visual_guide()
    valid_ids = {item["id"] for item in dataset["checklist"]}
    cleaned_ids = sorted({str(cid).strip() for cid in checked_ids if str(cid).strip() in valid_ids})

    if student_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.cursor()
            _ensure_checklist_table(cur)
            cur.execute(
                """
                INSERT INTO linkedin_visual_checklists (student_id, checked_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    checked_json = excluded.checked_json,
                    updated_at = excluded.updated_at
                """,
                (str(student_id).strip(), json.dumps(cleaned_ids), utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None:
        session_store["linkedin_visual_checked"] = cleaned_ids

    return get_linkedin_visual_checklist_state(
        student_id=student_id,
        session_store=session_store,
        data=dataset,
        db_path=db_path,
    )
