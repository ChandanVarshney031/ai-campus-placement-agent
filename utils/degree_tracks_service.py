"""
Degree-Based Tracks Service (#2371)
===================================
Provides curated degree tracks (BCA, MCA, B.Sc, B.Tech/BE) from `data/degree_tracks.json`
with common roles, eligibility notes, priority skills, and non-engineering resume
presentation advice.

Persists each student's optional selected degree track and supplies default context
for roadmap generation and role skill-gap evaluation when selected, while keeping
all existing workflows completely unchanged when no degree track is selected.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

from config import Config
from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

_DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "degree_tracks.json"


def load_degree_tracks_catalog(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load the curated degree tracks dataset with its last_reviewed date."""
    path = Path(data_path) if data_path else _DATA_PATH
    with path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    return {
        "schema_version": str(payload.get("schema_version", "1.0")),
        "last_reviewed": str(payload.get("last_reviewed", "")),
        "description": str(payload.get("description", "")),
        "tracks": list(payload.get("tracks", [])),
    }


def get_degree_track(
    degree_id: Optional[str],
    *,
    data_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Return a single degree track by ID (case-insensitive), or None if unset/missing."""
    clean = (degree_id or "").strip().lower()
    if not clean:
        return None
    catalog = load_degree_tracks_catalog(data_path)
    for track in catalog["tracks"]:
        if str(track.get("id", "")).lower() == clean:
            return track
    return None


def _open_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS student_degree_tracks (
            student_id TEXT PRIMARY KEY,
            degree_id TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def get_student_degree_id(
    student_id: str = "default_student",
    *,
    db_path: Optional[str] = None,
) -> Optional[str]:
    """Return the persisted degree_id for a student, or None if not selected."""
    if not student_id:
        return None
    conn = _open_conn(db_path)
    try:
        row = conn.execute(
            "SELECT degree_id FROM student_degree_tracks WHERE student_id = ?",
            (student_id,),
        ).fetchone()
        return row["degree_id"] if row else None
    finally:
        conn.close()


def set_student_degree_track(
    student_id: str,
    degree_id: Optional[str],
    *,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Save or clear a student's selected degree track."""
    clean = (degree_id or "").strip().lower()
    if not clean or clean in ("none", "clear"):
        clear_student_degree_track(student_id, db_path=db_path)
        return None

    track = get_degree_track(clean, data_path=data_path)
    if track is None:
        raise ValueError(f"Unsupported degree track '{degree_id}'.")

    conn = _open_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO student_degree_tracks (student_id, degree_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                degree_id = excluded.degree_id,
                updated_at = excluded.updated_at
            """,
            (student_id, track["id"], utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    return track


def clear_student_degree_track(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> None:
    """Remove any stored degree track preference for a student."""
    if not student_id:
        return
    conn = _open_conn(db_path)
    try:
        conn.execute("DELETE FROM student_degree_tracks WHERE student_id = ?", (student_id,))
        conn.commit()
    finally:
        conn.close()


def resolve_degree_context(
    student_id: str,
    *,
    explicit_degree_id: Optional[str] = None,
    session_store: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve explicit -> session -> persisted degree track cleanly (None when unset)."""
    candidates = [explicit_degree_id]
    if session_store is not None:
        candidates.append(session_store.get("active_degree_track"))
    if student_id:
        candidates.append(get_student_degree_id(student_id, db_path=db_path))

    for cand in candidates:
        if cand:
            track = get_degree_track(str(cand), data_path=data_path)
            if track is not None:
                return track
    return None


def apply_degree_context_to_roadmap_inputs(
    missing_skills: List[Any],
    degree_track: Optional[Dict[str, Any]],
    *,
    target_role: str = "Target Role",
    candidate_skills: Optional[List[str]] = None,
) -> tuple[List[Any], str]:
    """Augment roadmap inputs with selected degree priorities; no-op when unselected."""
    if not degree_track:
        return list(missing_skills), target_role

    owned_norm = {str(s).strip().lower() for s in (candidate_skills or []) if str(s).strip()}
    merged: List[Any] = []
    seen: set[str] = set()

    # Keep explicit analysis gaps first, preserving importance dictionaries
    for item in missing_skills or []:
        if isinstance(item, dict):
            sk = str(item.get("skill") or "").strip()
            if sk and sk.lower() not in seen:
                seen.add(sk.lower())
                merged.append(item)
        elif isinstance(item, str) and item.strip():
            sk = item.strip()
            if sk.lower() not in seen:
                seen.add(sk.lower())
                merged.append(sk)

    # Supplement with degree priority skills the candidate does not already list
    for p in degree_track.get("priority_skills", []):
        sk = str(p.get("skill") or "").strip()
        if not sk:
            continue
        sk_low = sk.lower()
        if sk_low in seen or sk_low in owned_norm:
            continue
        seen.add(sk_low)
        merged.append(
            {
                "skill": sk,
                "importance": p.get("importance", "High"),
                "difficulty": p.get("difficulty", "Beginner"),
            }
        )

    effective_role = target_role
    if not effective_role or effective_role == "Target Role":
        common_roles = degree_track.get("common_roles") or []
        short = degree_track.get("short_name") or degree_track.get("name") or ""
        if common_roles:
            effective_role = f"{common_roles[0]} ({short})" if short else common_roles[0]

    return merged, effective_role


def compute_degree_skill_gap(
    candidate_skills: List[str],
    degree_track: Dict[str, Any],
) -> Dict[str, Any]:
    """Compare candidate skills against the selected degree track's priority skills."""
    owned_norm = {str(s).strip().lower() for s in (candidate_skills or []) if str(s).strip()}
    matched: List[str] = []
    missing: List[Dict[str, Any]] = []

    for entry in degree_track.get("priority_skills", []):
        sk = str(entry.get("skill") or "").strip()
        if not sk:
            continue
        if sk.lower() in owned_norm:
            matched.append(sk)
        else:
            missing.append(entry)

    total = len(matched) + len(missing)
    readiness_pct = round((len(matched) / total) * 100) if total else 0
    return {
        "degree_id": degree_track["id"],
        "degree_name": degree_track["name"],
        "matched_skills": matched,
        "missing_priorities": missing,
        "readiness_pct": readiness_pct,
    }
