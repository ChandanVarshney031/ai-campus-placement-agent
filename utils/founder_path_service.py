"""
Campus Founder Path vs. Placements Guide Service (#2714)
=========================================================
Loads curated overview topics (idea validation, campus incubators, early-stage
funding), outcomes disclaimer, path comparison matrix, and campus resource links
from `data/founder_path_guide.json`, and persists per-student decision checklist progress.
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
DATA_FILE_PATH = PROJECT_ROOT / "data" / "founder_path_guide.json"
REQUIRED_SECTION_IDS = {"idea_validation", "campus_incubators", "early_funding"}


class FounderPathDataError(ValueError):
    """Raised when `data/founder_path_guide.json` is missing or malformed."""


def load_founder_path_guide(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads and validates the curated founder-vs-placement guide JSON dataset."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.exists():
        raise FounderPathDataError(f"Founder path guide data file not found at {target}")

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise FounderPathDataError(f"Invalid JSON in {target}: {exc}") from exc

    if not isinstance(payload, dict):
        raise FounderPathDataError("Founder path guide data must be a JSON object.")

    if not str(payload.get("last_reviewed") or "").strip():
        raise FounderPathDataError("Missing required 'last_reviewed' date in founder path guide.")

    disclaimer = str(payload.get("outcomes_disclaimer") or "").strip()
    if "vary" not in disclaimer.lower():
        raise FounderPathDataError("Guide must explicitly state that outcomes vary.")

    sections = payload.get("overview_sections") or []
    section_ids = {s.get("id") for s in sections if isinstance(s, dict)}
    if not REQUIRED_SECTION_IDS.issubset(section_ids):
        raise FounderPathDataError(
            "Guide must cover idea validation, campus incubators, and early-stage funding."
        )

    resources = payload.get("campus_resources") or []
    checklist = payload.get("decision_checklist") or []
    if not resources or not checklist:
        raise FounderPathDataError("Guide must include campus_resources and decision_checklist items.")

    return copy.deepcopy(payload)


def _ensure_checklist_table(cur: sqlite3.Cursor) -> None:
    cur.execute("""
        CREATE TABLE IF NOT EXISTS founder_path_checklists (
            student_id TEXT PRIMARY KEY,
            checked_json TEXT NOT NULL DEFAULT '[]',
            preferred_path TEXT DEFAULT 'undecided',
            updated_at TEXT NOT NULL
        )
    """)


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def get_founder_path_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Loads persisted decision checklist items and path preference."""
    dataset = data or load_founder_path_guide()
    valid_ids = {item["id"] for item in dataset["decision_checklist"]}

    checked_raw: List[str] = []
    preferred_path = "undecided"
    if student_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.cursor()
            _ensure_checklist_table(cur)
            row = cur.execute(
                "SELECT checked_json, preferred_path FROM founder_path_checklists WHERE student_id = ?",
                (str(student_id).strip(),),
            ).fetchone()
            if row:
                parsed = json.loads(row["checked_json"] or "[]")
                if isinstance(parsed, list):
                    checked_raw = parsed
                preferred_path = str(row["preferred_path"] or "undecided")
        finally:
            conn.close()
    elif session_store is not None:
        checked_raw = list(session_store.get("founder_path_checked") or [])
        preferred_path = str(session_store.get("founder_path_pref") or "undecided")

    checked_set = {str(cid) for cid in checked_raw if str(cid) in valid_ids}
    checklist_items = [
        {**item, "checked": item["id"] in checked_set}
        for item in dataset["decision_checklist"]
    ]
    checked_count = sum(1 for item in checklist_items if item["checked"])
    total_count = len(checklist_items)

    return {
        "checklist": checklist_items,
        "checked_ids": sorted(checked_set),
        "checked_count": checked_count,
        "total_count": total_count,
        "completion_pct": round((checked_count / max(1, total_count)) * 100.0, 1),
        "preferred_path": preferred_path,
    }


def save_founder_path_checklist_progress(
    checked_ids: List[str],
    *,
    preferred_path: Optional[str] = None,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Saves ticked decision checklist items across requests/sessions."""
    dataset = data or load_founder_path_guide()
    valid_ids = {item["id"] for item in dataset["decision_checklist"]}
    cleaned_ids = sorted({str(cid).strip() for cid in checked_ids if str(cid).strip() in valid_ids})

    path_choice = str(preferred_path or "undecided").strip().lower()
    if path_choice not in {"undecided", "placement", "startup", "hybrid"}:
        path_choice = "undecided"

    if student_id:
        conn = _get_db_connection(db_path=db_path)
        try:
            cur = conn.cursor()
            _ensure_checklist_table(cur)
            cur.execute(
                """
                INSERT INTO founder_path_checklists (student_id, checked_json, preferred_path, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    checked_json = excluded.checked_json,
                    preferred_path = excluded.preferred_path,
                    updated_at = excluded.updated_at
                """,
                (str(student_id).strip(), json.dumps(cleaned_ids), path_choice, utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None:
        session_store["founder_path_checked"] = cleaned_ids
        session_store["founder_path_pref"] = path_choice

    return get_founder_path_state(
        student_id=student_id,
        session_store=session_store,
        data=dataset,
        db_path=db_path,
    )
