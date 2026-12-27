"""
Funding & Mentorship Programmes Directory Service (#2373)
=========================================================
Loads curated scholarships, fellowships, grants, and mentorship programmes from
data/funding_mentorship_programmes.json, applies combined filters (year, gender
focus, branch, deadline window, expired visibility), persists per-student
bookmarks in SQLite, and adds deadlines to the placement application tracker.
"""

from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

from config import Config
from utils.application_tracker import create_application
from utils.utc_datetime import utc_now_iso, utc_today
from db.connection import open_sqlite_connection

_DATA_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "funding_mentorship_programmes.json"
)

DEADLINE_WINDOW_DAYS: Dict[str, Optional[int]] = {
    "all": None,
    "within_14_days": 14,
    "within_30_days": 30,
    "within_90_days": 90,
}


def load_programmes_catalog(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load the curated funding & mentorship directory JSON with last_reviewed date."""
    path = Path(data_path) if data_path else _DATA_PATH
    with path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    return {
        "schema_version": str(payload.get("schema_version", "1.0")),
        "last_reviewed": str(payload.get("last_reviewed", "")),
        "programmes": list(payload.get("programmes", [])),
    }


def _open_directory_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_directory_tables(conn)
    return conn


def ensure_directory_tables(conn: sqlite3.Connection) -> None:
    """Ensure SQLite tables exist for programme bookmarks and tracker exports."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS funding_programme_bookmarks (
            student_id TEXT NOT NULL,
            programme_id TEXT NOT NULL,
            bookmarked_at TEXT NOT NULL,
            PRIMARY KEY (student_id, programme_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS funding_programme_tracker_links (
            student_id TEXT NOT NULL,
            programme_id TEXT NOT NULL,
            application_id TEXT NOT NULL,
            added_at TEXT NOT NULL,
            PRIMARY KEY (student_id, programme_id)
        )
        """
    )
    conn.commit()


def _parse_iso_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw).strip()[:10])
    except ValueError:
        return None


def filter_programmes(
    student_id: str = "default_student",
    *,
    year: Optional[str] = None,
    gender_focus: Optional[str] = None,
    branch: Optional[str] = None,
    deadline_window: Optional[str] = None,
    include_expired: bool = False,
    bookmarked_only: bool = False,
    search: Optional[str] = None,
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Filter funding & mentorship programmes, hiding expired ones by default."""
    catalog = load_programmes_catalog(data_path)
    today = reference_date or utc_today()

    conn = _open_directory_db(db_path)
    try:
        bm_rows = conn.execute(
            "SELECT programme_id FROM funding_programme_bookmarks WHERE student_id = ?",
            (student_id,),
        ).fetchall()
        bookmarked_ids = {row["programme_id"] for row in bm_rows}

        tr_rows = conn.execute(
            "SELECT programme_id, application_id FROM funding_programme_tracker_links WHERE student_id = ?",
            (student_id,),
        ).fetchall()
        tracked_map = {row["programme_id"]: row["application_id"] for row in tr_rows}
    finally:
        conn.close()

    clean_year = (year or "all").strip()
    clean_gender = (gender_focus or "all").strip().lower()
    clean_branch = (branch or "all").strip()
    clean_window = (deadline_window or "all").strip().lower()
    if clean_window not in DEADLINE_WINDOW_DAYS:
        raise ValueError(
            f"Unsupported deadline_window '{deadline_window}'. "
            f"Choose from: {', '.join(DEADLINE_WINDOW_DAYS.keys())}."
        )
    max_days = DEADLINE_WINDOW_DAYS[clean_window]
    query = (search or "").strip().lower()

    all_years: set[str] = set()
    all_branches: set[str] = set()
    visible_items: List[Dict[str, Any]] = []
    expired_hidden_count = 0

    for raw in catalog["programmes"]:
        years = list(raw.get("eligible_years", []))
        branches = list(raw.get("branches", []))
        all_years.update(years)
        all_branches.update(branches)

        deadline_dt = _parse_iso_date(raw.get("deadline"))
        days_remaining = (deadline_dt - today).days if deadline_dt else None
        is_expired = days_remaining is not None and days_remaining < 0

        if is_expired and not include_expired:
            expired_hidden_count += 1
            continue

        if clean_year.lower() != "all" and clean_year not in years:
            continue

        raw_gender = str(raw.get("gender_focus", "all")).lower()
        if clean_gender != "all" and raw_gender != clean_gender:
            continue

        if clean_branch.lower() != "all":
            if clean_branch not in branches and "All Branches" not in branches:
                continue

        if max_days is not None:
            if days_remaining is None or days_remaining < 0 or days_remaining > max_days:
                continue

        is_bookmarked = raw["id"] in bookmarked_ids
        if bookmarked_only and not is_bookmarked:
            continue

        if query:
            hay = " ".join(
                [
                    str(raw.get("name", "")),
                    str(raw.get("provider", "")),
                    str(raw.get("eligibility", "")),
                    str(raw.get("benefits", "")),
                ]
            ).lower()
            if query not in hay:
                continue

        visible_items.append(
            {
                **raw,
                "days_remaining": days_remaining,
                "is_expired": is_expired,
                "is_bookmarked": is_bookmarked,
                "in_tracker": raw["id"] in tracked_map,
                "tracker_application_id": tracked_map.get(raw["id"], ""),
            }
        )

    visible_items.sort(key=lambda item: (item["is_expired"], str(item.get("deadline") or "9999-99-99")))

    return {
        "schema_version": catalog["schema_version"],
        "last_reviewed": catalog["last_reviewed"],
        "total_catalog_count": len(catalog["programmes"]),
        "visible_count": len(visible_items),
        "expired_hidden_count": expired_hidden_count,
        "bookmarked_count": len(bookmarked_ids),
        "tracked_count": len(tracked_map),
        "filter_options": {
            "years": sorted(all_years),
            "branches": sorted(all_branches),
            "gender_options": [
                {"key": "all", "label": "All Genders"},
                {"key": "women_non_binary", "label": "Women / Underrepresented Genders"},
            ],
            "deadline_windows": [
                {"key": "all", "label": "All Upcoming Deadlines"},
                {"key": "within_14_days", "label": "Within 14 Days"},
                {"key": "within_30_days", "label": "Within 30 Days"},
                {"key": "within_90_days", "label": "Within 90 Days"},
            ],
        },
        "programmes": visible_items,
    }


def toggle_programme_bookmark(
    student_id: str,
    programme_id: str,
    *,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Bookmark or unbookmark a programme persistently for the given student."""
    catalog = load_programmes_catalog(data_path)
    valid_ids = {p["id"] for p in catalog["programmes"]}
    clean_id = (programme_id or "").strip()
    if clean_id not in valid_ids:
        raise ValueError(f"Unknown programme_id '{programme_id}'.")

    conn = _open_directory_db(db_path)
    try:
        existing = conn.execute(
            "SELECT 1 FROM funding_programme_bookmarks WHERE student_id = ? AND programme_id = ?",
            (student_id, clean_id),
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM funding_programme_bookmarks WHERE student_id = ? AND programme_id = ?",
                (student_id, clean_id),
            )
            bookmarked = False
        else:
            conn.execute(
                """
                INSERT INTO funding_programme_bookmarks (student_id, programme_id, bookmarked_at)
                VALUES (?, ?, ?)
                """,
                (student_id, clean_id, utc_now_iso()),
            )
            bookmarked = True
        conn.commit()
    finally:
        conn.close()

    return {
        "programme_id": clean_id,
        "student_id": student_id,
        "is_bookmarked": bookmarked,
    }


def add_programme_deadline_to_tracker(
    student_id: str,
    programme_id: str,
    *,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Add a funding/mentorship deadline entry to the student's application tracker."""
    catalog = load_programmes_catalog(data_path)
    by_id = {p["id"]: p for p in catalog["programmes"]}
    clean_id = (programme_id or "").strip()
    if clean_id not in by_id:
        raise ValueError(f"Unknown programme_id '{programme_id}'.")

    prog = by_id[clean_id]
    conn = _open_directory_db(db_path)
    try:
        existing = conn.execute(
            "SELECT application_id FROM funding_programme_tracker_links "
            "WHERE student_id = ? AND programme_id = ?",
            (student_id, clean_id),
        ).fetchone()
        if existing:
            return {
                "programme_id": clean_id,
                "already_tracked": True,
                "application_id": existing["application_id"],
                "deadline": prog["deadline"],
            }
    finally:
        conn.close()

    created_app = create_application(
        student_id,
        {
            "company": prog["provider"],
            "role": f"{prog['name']} ({prog['programme_type']})",
            "link": prog["official_url"],
            "deadline": prog["deadline"],
            "status": "saved",
            "notes": f"Eligibility: {prog['eligibility']} | Benefits: {prog['benefits']}",
        },
        db_path=db_path,
    )

    conn = _open_directory_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO funding_programme_tracker_links (
                student_id, programme_id, application_id, added_at
            ) VALUES (?, ?, ?, ?)
            """,
            (student_id, clean_id, created_app["id"], utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "programme_id": clean_id,
        "already_tracked": False,
        "application_id": created_app["id"],
        "deadline": prog["deadline"],
    }
