"""
Customizable Dashboard Card Layout Service (#2382)
==================================================
Lets students hide, show, and reorder dashboard cards with per-student SQLite
persistence (plus session fallback), accessible keyboard & pointer reordering,
instant reset to defaults, and automatic inclusion of newly added cards in
existing saved layouts.
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
from typing import Any, Dict, List, MutableMapping, Optional, Sequence

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

DEFAULT_DASHBOARD_CARDS: List[Dict[str, str]] = [
    {
        "id": "next_action",
        "title": "Recommended Next Step",
        "description": "Contextual highest-impact next action and one-click shortcut.",
        "dom_id": "nextBestActionCard",
    },
    {
        "id": "daily_streak",
        "title": "Daily Preparation Streak",
        "description": "Current active streak count and personal best calendar link.",
        "dom_id": "dailyStreakCard",
    },
    {
        "id": "study_timer",
        "title": "Study Timer & Weekly Effort",
        "description": "Live topic timer and weekly preparation hour breakdown.",
        "dom_id": "studyTimeTrackerCard",
    },
    {
        "id": "readiness_summary",
        "title": "Placement Readiness Summary",
        "description": "Executive ATS score, job match score, evidence, and formatting diagnostics.",
        "dom_id": "placementReadinessSummaryCard",
    },
    {
        "id": "aptitude_readiness",
        "title": "Online Aptitude Screening Readiness",
        "description": "Quantitative, logical, and verbal practice diagnostics.",
        "dom_id": "aptitudeReadinessCard",
    },
    {
        "id": "company_benchmark",
        "title": "Company Hiring Readiness Benchmark",
        "description": "Comparison against the target company's campus recruitment bar.",
        "dom_id": "companyBenchmarkCard",
    },
]

_SESSION_LAYOUT_KEY = "dashboard_card_layout"


class DashboardLayoutError(Exception):
    """Raised when dashboard layout update input fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dashboard_card_layouts (
            student_id TEXT PRIMARY KEY,
            order_json TEXT NOT NULL,
            hidden_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def merge_dashboard_layout(
    saved_order: Optional[Sequence[str]],
    saved_hidden: Optional[Sequence[str]],
    *,
    catalog: Sequence[Dict[str, str]] = DEFAULT_DASHBOARD_CARDS,
    is_customized: bool = False,
) -> Dict[str, Any]:
    """
    Merges a student's saved card order and hidden set with the active `catalog`.
    Guarantees:
      - Obsolete card IDs are ignored safely.
      - Any NEW card ID present in `catalog` (not yet in `saved_order` or
        `saved_hidden`) appears by default as visible.
    """
    catalog_list = [dict(c) for c in catalog]
    catalog_by_id = {c["id"]: c for c in catalog_list}

    ordered_ids: List[str] = []
    seen = set()
    for cid in saved_order or []:
        cid_str = str(cid).strip()
        if cid_str in catalog_by_id and cid_str not in seen:
            ordered_ids.append(cid_str)
            seen.add(cid_str)

    # Append any new catalog cards that were not in the saved order -> visible by default!
    hidden_set = {
        str(cid).strip()
        for cid in (saved_hidden or [])
        if str(cid).strip() in catalog_by_id
    }
    for card in catalog_list:
        if card["id"] not in seen:
            ordered_ids.append(card["id"])
            seen.add(card["id"])

    cards_out: List[Dict[str, Any]] = []
    ordered_visible_ids: List[str] = []
    hidden_out: List[str] = []

    for cid in ordered_ids:
        meta = copy.deepcopy(catalog_by_id[cid])
        is_hidden = cid in hidden_set
        meta["visible"] = not is_hidden
        meta["hidden"] = is_hidden
        cards_out.append(meta)
        if is_hidden:
            hidden_out.append(cid)
        else:
            ordered_visible_ids.append(cid)

    return {
        "is_customized": is_customized,
        "cards": cards_out,
        "order_ids": ordered_ids,
        "ordered_visible_ids": ordered_visible_ids,
        "hidden_ids": hidden_out,
        "visible_count": len(ordered_visible_ids),
        "total_count": len(cards_out),
    }


def get_dashboard_layout(
    student_id: Optional[str] = None,
    *,
    session_store: Optional[MutableMapping[str, Any]] = None,
    catalog: Sequence[Dict[str, str]] = DEFAULT_DASHBOARD_CARDS,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Loads persisted card layout for `student_id` (or session fallback)."""
    owner = str(student_id or "").strip()
    saved_order: Optional[List[str]] = None
    saved_hidden: Optional[List[str]] = None
    customized = False

    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            row = conn.execute(
                "SELECT order_json, hidden_json FROM dashboard_card_layouts WHERE student_id = ?",
                (owner,),
            ).fetchone()
            if row:
                customized = True
                try:
                    saved_order = json.loads(row["order_json"] or "[]")
                except Exception:
                    saved_order = []
                try:
                    saved_hidden = json.loads(row["hidden_json"] or "[]")
                except Exception:
                    saved_hidden = []
        finally:
            conn.close()
    elif session_store is not None and isinstance(session_store.get(_SESSION_LAYOUT_KEY), dict):
        customized = True
        sess_layout = session_store[_SESSION_LAYOUT_KEY]
        saved_order = list(sess_layout.get("order_ids") or [])
        saved_hidden = list(sess_layout.get("hidden_ids") or [])

    return merge_dashboard_layout(
        saved_order,
        saved_hidden,
        catalog=catalog,
        is_customized=customized,
    )


def save_dashboard_layout(
    *,
    student_id: Optional[str] = None,
    order_ids: Sequence[str],
    hidden_ids: Optional[Sequence[str]] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    catalog: Sequence[Dict[str, str]] = DEFAULT_DASHBOARD_CARDS,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persists a student's custom card order and hidden set."""
    if not isinstance(order_ids, (list, tuple)):
        raise DashboardLayoutError("order_ids must be a list of card IDs.")
    if hidden_ids is not None and not isinstance(hidden_ids, (list, tuple)):
        raise DashboardLayoutError("hidden_ids must be a list of card IDs.")

    merged = merge_dashboard_layout(
        order_ids,
        hidden_ids or [],
        catalog=catalog,
        is_customized=True,
    )

    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                """
                INSERT INTO dashboard_card_layouts (student_id, order_json, hidden_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    order_json = excluded.order_json,
                    hidden_json = excluded.hidden_json,
                    updated_at = excluded.updated_at
                """,
                (
                    owner,
                    json.dumps(merged["order_ids"]),
                    json.dumps(merged["hidden_ids"]),
                    utc_now_iso(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None:
        session_store[_SESSION_LAYOUT_KEY] = {
            "order_ids": list(merged["order_ids"]),
            "hidden_ids": list(merged["hidden_ids"]),
        }

    return merged


def reset_dashboard_layout(
    *,
    student_id: Optional[str] = None,
    session_store: Optional[MutableMapping[str, Any]] = None,
    catalog: Sequence[Dict[str, str]] = DEFAULT_DASHBOARD_CARDS,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Resets custom layout so all cards reappear in default order."""
    owner = str(student_id or "").strip()
    if owner:
        conn = _get_db_connection(db_path=db_path)
        try:
            conn.execute(
                "DELETE FROM dashboard_card_layouts WHERE student_id = ?",
                (owner,),
            )
            conn.commit()
        finally:
            conn.close()

    if session_store is not None and _SESSION_LAYOUT_KEY in session_store:
        session_store.pop(_SESSION_LAYOUT_KEY, None)

    return merge_dashboard_layout(
        None,
        None,
        catalog=catalog,
        is_customized=False,
    )
