"""
Startup Hiring, Equity & Offer Evaluation Guide Service (#2433)
===============================================================
Loads curated startup hiring content (portfolio focus, take-home tasks,
equity basics, cold outreach) with worked examples and a last-reviewed date
from `data/startup_hiring_guide.json`, links to the existing outreach generator,
and persists startup offer evaluation checklist progress (funding, team,
runway, equity, role, contract).
"""

from __future__ import annotations

import copy
import json
import os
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
DATA_FILE_PATH = PROJECT_ROOT / "data" / "startup_hiring_guide.json"
OUTREACH_GENERATOR_URL = "/outreach-writer"
_SESSION_CHECKLIST_KEY = "startup_offer_checklist_checked"


class StartupHiringGuideError(Exception):
    """Raised when startup hiring guide data or checklist input fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_startup_hiring_guide(
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Loads and validates `data/startup_hiring_guide.json`."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.is_file():
        raise StartupHiringGuideError(f"Startup hiring data file not found: {target}", status_code=500)

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StartupHiringGuideError(f"Failed to parse startup hiring data: {exc}", status_code=500) from exc

    last_reviewed = str(raw.get("last_reviewed") or "").strip()
    try:
        date.fromisoformat(last_reviewed)
    except ValueError as exc:
        raise StartupHiringGuideError(f"Invalid last_reviewed date: {last_reviewed!r}", status_code=500) from exc

    topics = raw.get("topics") or []
    topic_ids = {str(t.get("id") or "") for t in topics}
    required_topics = {"portfolio_focus", "take_home_tasks", "equity_basics", "cold_outreach"}
    if not required_topics.issubset(topic_ids):
        raise StartupHiringGuideError(
            "Startup guide must cover portfolio_focus, take_home_tasks, equity_basics, and cold_outreach.",
            status_code=500,
        )

    for topic in topics:
        ex = topic.get("example") or {}
        if not ex.get("good") or not ex.get("title"):
            raise StartupHiringGuideError(
                f"Topic {topic.get('id')!r} must include a worked example.",
                status_code=500,
            )

    checklist = raw.get("offer_checklist") or []
    categories_lower = {str(c.get("category") or "").strip().lower() for c in checklist}
    for req_cat in ("funding", "team", "runway"):
        if req_cat not in categories_lower:
            raise StartupHiringGuideError(
                f"offer_checklist must include a '{req_cat}' evaluation item.",
                status_code=500,
            )

    if not str(raw.get("outreach_generator_url") or "").strip():
        raw["outreach_generator_url"] = OUTREACH_GENERATOR_URL

    return copy.deepcopy(raw)


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS startup_offer_checklist_progress (
            student_id TEXT PRIMARY KEY,
            checked_ids_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def get_startup_offer_checklist_state(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
    data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Loads startup hiring guide and persisted offer evaluation checklist progress."""
    guide = data if data is not None else load_startup_hiring_guide()
    valid_ids = {item["id"] for item in guide["offer_checklist"]}

    checked_ids: List[str] = []
    if student_id:
        conn = _get_db_connection(db_path)
        try:
            row = conn.execute(
                "SELECT checked_ids_json FROM startup_offer_checklist_progress WHERE student_id = ?",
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
        for item in guide["offer_checklist"]
    ]
    return {
        "guide": guide,
        "offer_checklist": items,
        "checked_ids": checked_ids,
        "completed_count": len(checked_ids),
        "total_count": len(items),
    }


def save_startup_offer_checklist_progress(
    *,
    checked_ids: Sequence[str],
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Validates and persists ticked startup offer checklist items."""
    guide = load_startup_hiring_guide()
    valid_ids = {item["id"] for item in guide["offer_checklist"]}
    if not isinstance(checked_ids, (list, tuple, set)):
        raise StartupHiringGuideError("checked_ids must be a list of checklist item IDs.", status_code=400)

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
                    INSERT INTO startup_offer_checklist_progress (student_id, checked_ids_json, updated_at)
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

    return get_startup_offer_checklist_state(
        student_id=student_id,
        session_store=session_store,
        db_path=db_path,
        data=guide,
    )
