"""
Open-Source Contribution Starter Service (#1956)
================================================
Loads curated open-source starter steps, resume contribution templates, and
well-known programmes from `data/open_source_programs.json`, and persists each
student's checklist progress in SQLite.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

try:
    from config import Config
except Exception:
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))


from db.connection import open_sqlite_connection
ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_PATH = ROOT_DIR / "data" / "open_source_programs.json"


class OpenSourceStarterError(Exception):
    """Raised when starter checklist input or persistence validation fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or getattr(Config, "DATABASE_PATH", "placement_agent.db")
    os.makedirs(os.path.dirname(str(target_db)) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS open_source_checklist_progress (
            student_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (student_id, item_id)
        )
        """
    )
    conn.commit()
    return conn


def load_open_source_guide(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads the curated open-source starter path, templates, and programmes."""
    path = Path(data_path) if data_path else DEFAULT_DATA_PATH
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Invalid open-source programs dataset format.")
    return payload


def _all_checklist_item_ids(guide: Dict[str, Any]) -> Set[str]:
    ids: Set[str] = set()
    for step in guide.get("steps", []):
        for item in step.get("checklist", []):
            item_id = str(item.get("id") or "").strip()
            if item_id:
                ids.add(item_id)
    return ids


def get_student_starter_state(
    student_id: str,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Returns curated starter steps, templates, programmes, and saved ticks for `student_id`."""
    clean_sid = str(student_id or "").strip()
    guide = load_open_source_guide(data_path=data_path)

    completed_ids: Set[str] = set()
    if clean_sid:
        conn = _get_db_connection(db_path)
        try:
            rows = conn.execute(
                "SELECT item_id FROM open_source_checklist_progress WHERE student_id = ? AND completed = 1",
                (clean_sid,),
            ).fetchall()
            completed_ids = {str(r["item_id"]) for r in rows}
        finally:
            conn.close()

    steps_out: List[Dict[str, Any]] = []
    total_count = 0
    completed_count = 0
    for step in guide.get("steps", []):
        checklist_items: List[Dict[str, Any]] = []
        step_done = 0
        for item in step.get("checklist", []):
            item_id = str(item.get("id") or "")
            is_done = item_id in completed_ids
            total_count += 1
            if is_done:
                completed_count += 1
                step_done += 1
            checklist_items.append(
                {
                    "id": item_id,
                    "text": item.get("text", ""),
                    "completed": is_done,
                }
            )
        steps_out.append(
            {
                "id": step.get("id", ""),
                "order": step.get("order", 0),
                "title": step.get("title", ""),
                "summary": step.get("summary", ""),
                "checklist": checklist_items,
                "completed_count": step_done,
                "total_count": len(checklist_items),
            }
        )

    progress_pct = round((completed_count / total_count) * 100) if total_count > 0 else 0
    return {
        "student_id": clean_sid,
        "last_reviewed": guide.get("last_reviewed", ""),
        "steps": steps_out,
        "resume_templates": guide.get("resume_templates", []),
        "programs": guide.get("programs", []),
        "completed_count": completed_count,
        "total_count": total_count,
        "progress_percent": progress_pct,
    }


def toggle_checklist_item(
    student_id: str,
    item_id: str,
    completed: bool = True,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Saves a student's tick-off state for a valid checklist item and returns updated state."""
    clean_sid = str(student_id or "").strip()
    if not clean_sid:
        raise OpenSourceStarterError("Student ID is required to save checklist progress.", status_code=401)

    clean_item_id = str(item_id or "").strip()
    guide = load_open_source_guide(data_path=data_path)
    valid_ids = _all_checklist_item_ids(guide)
    if clean_item_id not in valid_ids:
        raise OpenSourceStarterError(f"Unknown checklist item '{clean_item_id}'.", status_code=400)

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO open_source_checklist_progress (student_id, item_id, completed, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(student_id, item_id) DO UPDATE SET
                completed = excluded.completed,
                updated_at = excluded.updated_at
            """,
            (clean_sid, clean_item_id, 1 if completed else 0, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_student_starter_state(clean_sid, db_path=db_path, data_path=data_path)
