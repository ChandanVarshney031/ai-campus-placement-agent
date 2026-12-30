"""
Group-Study Matcher for Prep Partners.

Provides:
- Partner profiles and compatibility-scored matching with filters
- Group practice rooms with shared notes and participant management
- Session scheduling with RFC 5545 (.ics) and Google Calendar URL integration
- Safety & moderation controls (guidelines, reporting, blocking, host actions)
- Post-session peer feedback and reputation scoring
"""

from __future__ import annotations

import json
import sqlite3
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

PREP_TRACKS: List[str] = [
    "dsa",
    "core_cs",
    "system_design",
    "aptitude",
    "behavioral",
    "resume_review",
]

SKILL_LEVELS: List[str] = ["beginner", "intermediate", "advanced"]

STUDY_STYLES: List[str] = [
    "mock_interviews",
    "problem_solving",
    "accountability",
    "peer_review",
]

AVAILABILITY_SLOTS: List[str] = [
    "Mon Morning",
    "Mon Evening",
    "Tue Morning",
    "Tue Evening",
    "Wed Morning",
    "Wed Evening",
    "Thu Morning",
    "Thu Evening",
    "Fri Morning",
    "Fri Evening",
    "Sat Morning",
    "Sat Afternoon",
    "Sun Morning",
    "Sun Afternoon",
]

REPORT_CATEGORIES: List[str] = [
    "harassment",
    "no_show",
    "spam",
    "inappropriate_content",
    "off_topic",
    "safety_concern",
]


class GroupStudyError(Exception):
    """Domain error with HTTP status code for group-study matcher operations."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    _ensure_schema(conn)
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS study_partner_profiles (
            user_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            target_role TEXT NOT NULL DEFAULT 'Software Engineer',
            target_companies_json TEXT NOT NULL DEFAULT '[]',
            prep_tracks_json TEXT NOT NULL DEFAULT '["dsa"]',
            skill_level TEXT NOT NULL DEFAULT 'intermediate',
            timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
            availability_json TEXT NOT NULL DEFAULT '[]',
            preferred_group_size INTEGER NOT NULL DEFAULT 3,
            study_style TEXT NOT NULL DEFAULT 'problem_solving',
            bio TEXT NOT NULL DEFAULT '',
            safety_accepted INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS study_group_rooms (
            room_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            track TEXT NOT NULL,
            topic TEXT NOT NULL DEFAULT '',
            room_type TEXT NOT NULL DEFAULT 'problem_solving',
            max_participants INTEGER NOT NULL DEFAULT 4,
            host_user_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            shared_notes TEXT NOT NULL DEFAULT '',
            safety_code_required INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS study_room_members (
            room_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            status TEXT NOT NULL DEFAULT 'active',
            joined_at TEXT NOT NULL,
            PRIMARY KEY (room_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS study_sessions (
            session_id TEXT PRIMARY KEY,
            room_id TEXT NOT NULL,
            title TEXT NOT NULL,
            track TEXT NOT NULL,
            scheduled_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL DEFAULT 60,
            timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
            recurrence TEXT NOT NULL DEFAULT 'none',
            meeting_link TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS study_safety_reports (
            report_id TEXT PRIMARY KEY,
            reporter_user_id TEXT NOT NULL,
            reported_user_id TEXT NOT NULL,
            room_id TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS study_user_blocks (
            blocker_user_id TEXT NOT NULL,
            blocked_user_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (blocker_user_id, blocked_user_id)
        );

        CREATE TABLE IF NOT EXISTS study_partner_feedback (
            feedback_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL DEFAULT '',
            reviewer_user_id TEXT NOT NULL,
            reviewee_user_id TEXT NOT NULL,
            reliability INTEGER NOT NULL,
            preparedness INTEGER NOT NULL,
            communication INTEGER NOT NULL,
            helpfulness INTEGER NOT NULL,
            attended INTEGER NOT NULL DEFAULT 1,
            comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _parse_json_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
    except (ValueError, TypeError):
        pass
    return []


def _row_to_profile(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "user_id": row["user_id"],
        "display_name": row["display_name"],
        "target_role": row["target_role"],
        "target_companies": _parse_json_list(row["target_companies_json"]),
        "prep_tracks": _parse_json_list(row["prep_tracks_json"]),
        "skill_level": row["skill_level"],
        "timezone": row["timezone"],
        "availability": _parse_json_list(row["availability_json"]),
        "preferred_group_size": row["preferred_group_size"],
        "study_style": row["study_style"],
        "bio": row["bio"],
        "safety_accepted": bool(row["safety_accepted"]),
        "is_active": bool(row["is_active"]),
        "updated_at": row["updated_at"],
    }


def upsert_partner_profile(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    display_name = str(payload.get("display_name") or "").strip()
    if not display_name:
        raise GroupStudyError("display_name is required.", 400)

    target_role = str(payload.get("target_role") or "Software Engineer").strip()
    skill_level = str(payload.get("skill_level") or "intermediate").strip().lower()
    if skill_level not in SKILL_LEVELS:
        raise GroupStudyError(f"Invalid skill_level. Must be one of {SKILL_LEVELS}.", 400)

    study_style = str(payload.get("study_style") or "problem_solving").strip().lower()
    if study_style not in STUDY_STYLES:
        raise GroupStudyError(f"Invalid study_style. Must be one of {STUDY_STYLES}.", 400)

    prep_tracks = payload.get("prep_tracks") or ["dsa"]
    if isinstance(prep_tracks, str):
        prep_tracks = [t.strip() for t in prep_tracks.split(",") if t.strip()]
    prep_tracks = [t for t in prep_tracks if t in PREP_TRACKS] or ["dsa"]

    target_companies = payload.get("target_companies") or []
    if isinstance(target_companies, str):
        target_companies = [c.strip() for c in target_companies.split(",") if c.strip()]

    availability = payload.get("availability") or []
    if isinstance(availability, str):
        availability = [a.strip() for a in availability.split(",") if a.strip()]

    try:
        preferred_group_size = int(payload.get("preferred_group_size", 3))
    except (TypeError, ValueError):
        preferred_group_size = 3
    preferred_group_size = max(2, min(8, preferred_group_size))

    timezone_str = str(payload.get("timezone") or "Asia/Kolkata").strip()
    bio = str(payload.get("bio") or "").strip()[:500]
    safety_accepted = 1 if payload.get("safety_accepted") else 0
    now = _utc_now_iso()

    conn = _get_conn()
    try:
        existing = conn.execute(
            "SELECT safety_accepted, created_at FROM study_partner_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if existing and existing["safety_accepted"] and not safety_accepted:
            safety_accepted = 1
        created_at = existing["created_at"] if existing else now

        conn.execute(
            """
            INSERT INTO study_partner_profiles (
                user_id, display_name, target_role, target_companies_json,
                prep_tracks_json, skill_level, timezone, availability_json,
                preferred_group_size, study_style, bio, safety_accepted,
                is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                display_name = excluded.display_name,
                target_role = excluded.target_role,
                target_companies_json = excluded.target_companies_json,
                prep_tracks_json = excluded.prep_tracks_json,
                skill_level = excluded.skill_level,
                timezone = excluded.timezone,
                availability_json = excluded.availability_json,
                preferred_group_size = excluded.preferred_group_size,
                study_style = excluded.study_style,
                bio = excluded.bio,
                safety_accepted = excluded.safety_accepted,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                display_name,
                target_role,
                json.dumps(target_companies),
                json.dumps(prep_tracks),
                skill_level,
                timezone_str,
                json.dumps(availability),
                preferred_group_size,
                study_style,
                bio,
                safety_accepted,
                created_at,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM study_partner_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return _row_to_profile(row)
    finally:
        conn.close()


def get_partner_profile(user_id: str) -> Optional[Dict[str, Any]]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM study_partner_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return _row_to_profile(row) if row else None
    finally:
        conn.close()


def accept_safety_guidelines(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT user_id FROM study_partner_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            raise GroupStudyError("Create your partner profile first before accepting guidelines.", 404)
        now = _utc_now_iso()
        conn.execute(
            "UPDATE study_partner_profiles SET safety_accepted = 1, updated_at = ? WHERE user_id = ?",
            (now, user_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM study_partner_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return _row_to_profile(updated)
    finally:
        conn.close()


def get_reputation_summary(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM study_partner_feedback WHERE reviewee_user_id = ?",
            (user_id,),
        ).fetchall()
        if not rows:
            return {
                "user_id": user_id,
                "total_reviews": 0,
                "overall_rating": 5.0,
                "attendance_rate": 100.0,
                "trust_tier": "New Partner",
                "badges": [],
            }

        total = len(rows)
        attended_count = sum(1 for r in rows if r["attended"])
        avg_rel = sum(r["reliability"] for r in rows) / total
        avg_prep = sum(r["preparedness"] for r in rows) / total
        avg_comm = sum(r["communication"] for r in rows) / total
        avg_help = sum(r["helpfulness"] for r in rows) / total
        overall = round((avg_rel + avg_prep + avg_comm + avg_help) / 4.0, 2)
        attendance_rate = round((attended_count / total) * 100.0, 1)

        badges: List[str] = []
        if total >= 3 and overall >= 4.5:
            badges.append("Top Rated Partner")
        if total >= 3 and attendance_rate >= 90.0:
            badges.append("Reliable Show-Up")
        if avg_help >= 4.5:
            badges.append("Helpful Peer")

        if overall >= 4.6 and total >= 5:
            trust_tier = "Gold Mentor"
        elif overall >= 4.0 and total >= 2:
            trust_tier = "Verified Partner"
        else:
            trust_tier = "Active Partner"

        return {
            "user_id": user_id,
            "total_reviews": total,
            "overall_rating": overall,
            "attendance_rate": attendance_rate,
            "breakdown": {
                "reliability": round(avg_rel, 2),
                "preparedness": round(avg_prep, 2),
                "communication": round(avg_comm, 2),
                "helpfulness": round(avg_help, 2),
            },
            "trust_tier": trust_tier,
            "badges": badges,
        }
    finally:
        conn.close()


def compute_compatibility_score(
    seeker: Dict[str, Any],
    candidate: Dict[str, Any],
    candidate_reputation: Dict[str, Any],
) -> Dict[str, Any]:
    score = 0.0
    reasons: List[str] = []

    seeker_tracks = set(seeker.get("prep_tracks") or [])
    cand_tracks = set(candidate.get("prep_tracks") or [])
    shared_tracks = sorted(seeker_tracks & cand_tracks)
    if shared_tracks:
        track_pts = min(35.0, len(shared_tracks) * 15.0)
        score += track_pts
        reasons.append(f"Shared tracks: {', '.join(shared_tracks)}")

    seeker_avail = set(seeker.get("availability") or [])
    cand_avail = set(candidate.get("availability") or [])
    shared_avail = sorted(seeker_avail & cand_avail)
    if shared_avail:
        avail_pts = min(30.0, len(shared_avail) * 10.0)
        score += avail_pts
        reasons.append(f"Overlapping slots: {', '.join(shared_avail[:3])}")

    if seeker.get("skill_level") == candidate.get("skill_level"):
        score += 15.0
        reasons.append(f"Same skill level ({candidate.get('skill_level')})")
    else:
        score += 5.0

    if seeker.get("study_style") == candidate.get("study_style"):
        score += 10.0
        reasons.append(f"Matching style ({candidate.get('study_style')})")

    rep_rating = float(candidate_reputation.get("overall_rating", 5.0))
    score += min(10.0, (rep_rating / 5.0) * 10.0)

    return {
        "score": round(min(100.0, score), 1),
        "shared_tracks": shared_tracks,
        "shared_availability": shared_avail,
        "reasons": reasons,
    }


def find_compatible_partners(
    user_id: str, filters: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    filters = filters or {}
    conn = _get_conn()
    try:
        seeker_row = conn.execute(
            "SELECT * FROM study_partner_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        seeker = _row_to_profile(seeker_row) if seeker_row else {
            "user_id": user_id,
            "prep_tracks": ["dsa"],
            "skill_level": "intermediate",
            "availability": [],
            "study_style": "problem_solving",
        }

        blocked_rows = conn.execute(
            """
            SELECT blocked_user_id AS uid FROM study_user_blocks WHERE blocker_user_id = ?
            UNION
            SELECT blocker_user_id AS uid FROM study_user_blocks WHERE blocked_user_id = ?
            """,
            (user_id, user_id),
        ).fetchall()
        blocked_ids = {r["uid"] for r in blocked_rows}

        rows = conn.execute(
            "SELECT * FROM study_partner_profiles WHERE user_id != ? AND is_active = 1",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    track_filter = str(filters.get("track") or "").strip().lower()
    skill_filter = str(filters.get("skill_level") or "").strip().lower()
    style_filter = str(filters.get("study_style") or "").strip().lower()
    avail_filter = str(filters.get("availability") or "").strip()
    min_rep = float(filters.get("min_reputation") or 0.0)

    results: List[Dict[str, Any]] = []
    for row in rows:
        cand = _row_to_profile(row)
        if cand["user_id"] in blocked_ids:
            continue
        if track_filter and track_filter not in cand["prep_tracks"]:
            continue
        if skill_filter and cand["skill_level"] != skill_filter:
            continue
        if style_filter and cand["study_style"] != style_filter:
            continue
        if avail_filter and avail_filter not in cand["availability"]:
            continue

        rep = get_reputation_summary(cand["user_id"])
        if rep["overall_rating"] < min_rep:
            continue

        compat = compute_compatibility_score(seeker, cand, rep)
        results.append(
            {
                "profile": cand,
                "reputation": rep,
                "compatibility": compat,
            }
        )

    results.sort(key=lambda item: item["compatibility"]["score"], reverse=True)
    return results


def create_study_room(host_user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise GroupStudyError("Room name is required.", 400)

    track = str(payload.get("track") or "dsa").strip().lower()
    if track not in PREP_TRACKS:
        raise GroupStudyError(f"Invalid track. Must be one of {PREP_TRACKS}.", 400)

    topic = str(payload.get("topic") or "").strip()[:200]
    room_type = str(payload.get("room_type") or "problem_solving").strip().lower()
    if room_type not in STUDY_STYLES:
        room_type = "problem_solving"

    try:
        max_participants = int(payload.get("max_participants", 4))
    except (TypeError, ValueError):
        max_participants = 4
    max_participants = max(2, min(10, max_participants))

    room_id = f"room-{uuid.uuid4().hex[:10]}"
    now = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO study_group_rooms (
                room_id, name, track, topic, room_type, max_participants,
                host_user_id, status, shared_notes, safety_code_required,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', '', 1, ?, ?)
            """,
            (room_id, name, track, topic, room_type, max_participants, host_user_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO study_room_members (room_id, user_id, role, status, joined_at)
            VALUES (?, ?, 'host', 'active', ?)
            """,
            (room_id, host_user_id, now),
        )
        conn.commit()
    finally:
        conn.close()

    return get_study_room(room_id)


def list_study_rooms(track: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        if track:
            rows = conn.execute(
                "SELECT * FROM study_group_rooms WHERE track = ? ORDER BY created_at DESC",
                (track.strip().lower(),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM study_group_rooms ORDER BY created_at DESC"
            ).fetchall()

        rooms: List[Dict[str, Any]] = []
        for row in rows:
            members = conn.execute(
                "SELECT user_id, role, status, joined_at FROM study_room_members WHERE room_id = ? AND status = 'active'",
                (row["room_id"],),
            ).fetchall()
            rooms.append(
                {
                    "room_id": row["room_id"],
                    "name": row["name"],
                    "track": row["track"],
                    "topic": row["topic"],
                    "room_type": row["room_type"],
                    "max_participants": row["max_participants"],
                    "host_user_id": row["host_user_id"],
                    "status": row["status"],
                    "shared_notes": row["shared_notes"],
                    "participant_count": len(members),
                    "participants": [dict(m) for m in members],
                    "created_at": row["created_at"],
                }
            )
        return rooms
    finally:
        conn.close()


def get_study_room(room_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM study_group_rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if not row:
            raise GroupStudyError("Study room not found.", 404)
        members = conn.execute(
            "SELECT user_id, role, status, joined_at FROM study_room_members WHERE room_id = ? AND status = 'active'",
            (room_id,),
        ).fetchall()
        return {
            "room_id": row["room_id"],
            "name": row["name"],
            "track": row["track"],
            "topic": row["topic"],
            "room_type": row["room_type"],
            "max_participants": row["max_participants"],
            "host_user_id": row["host_user_id"],
            "status": row["status"],
            "shared_notes": row["shared_notes"],
            "participant_count": len(members),
            "participants": [dict(m) for m in members],
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def join_study_room(room_id: str, user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        room = conn.execute(
            "SELECT * FROM study_group_rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if not room:
            raise GroupStudyError("Study room not found.", 404)

        existing = conn.execute(
            "SELECT status FROM study_room_members WHERE room_id = ? AND user_id = ?",
            (room_id, user_id),
        ).fetchone()
        if existing and existing["status"] == "banned":
            raise GroupStudyError("You have been removed from this room by the host.", 403)
        if existing and existing["status"] == "active":
            return get_study_room(room_id)

        active_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM study_room_members WHERE room_id = ? AND status = 'active'",
            (room_id,),
        ).fetchone()["cnt"]
        if active_count >= room["max_participants"]:
            raise GroupStudyError("Study room is already full.", 409)

        now = _utc_now_iso()
        conn.execute(
            """
            INSERT INTO study_room_members (room_id, user_id, role, status, joined_at)
            VALUES (?, ?, 'member', 'active', ?)
            ON CONFLICT(room_id, user_id) DO UPDATE SET status = 'active', joined_at = excluded.joined_at
            """,
            (room_id, user_id, now),
        )
        conn.commit()
    finally:
        conn.close()
    return get_study_room(room_id)


def update_room_notes(room_id: str, user_id: str, notes: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        member = conn.execute(
            "SELECT status FROM study_room_members WHERE room_id = ? AND user_id = ?",
            (room_id, user_id),
        ).fetchone()
        if not member or member["status"] != "active":
            raise GroupStudyError("Join the room to edit shared practice notes.", 403)
        now = _utc_now_iso()
        conn.execute(
            "UPDATE study_group_rooms SET shared_notes = ?, updated_at = ? WHERE room_id = ?",
            (notes[:5000], now, room_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_study_room(room_id)


def moderate_room_member(
    room_id: str, host_user_id: str, target_user_id: str, action: str
) -> Dict[str, Any]:
    if action not in ("remove", "ban"):
        raise GroupStudyError("Moderation action must be 'remove' or 'ban'.", 400)
    conn = _get_conn()
    try:
        room = conn.execute(
            "SELECT host_user_id FROM study_group_rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if not room:
            raise GroupStudyError("Study room not found.", 404)
        if room["host_user_id"] != host_user_id:
            raise GroupStudyError("Only the room host can moderate members.", 403)
        if target_user_id == host_user_id:
            raise GroupStudyError("Host cannot moderate themselves.", 400)

        new_status = "banned" if action == "ban" else "removed"
        conn.execute(
            "UPDATE study_room_members SET status = ? WHERE room_id = ? AND user_id = ?",
            (new_status, room_id, target_user_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_study_room(room_id)


def schedule_study_session(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    room_id = str(payload.get("room_id") or "").strip()
    title = str(payload.get("title") or "").strip()
    scheduled_date = str(payload.get("scheduled_date") or "").strip()
    start_time = str(payload.get("start_time") or "19:00").strip()
    if not room_id or not title or not scheduled_date:
        raise GroupStudyError("room_id, title, and scheduled_date are required.", 400)

    try:
        datetime.strptime(f"{scheduled_date} {start_time}", "%Y-%m-%d %H:%M")
    except ValueError:
        raise GroupStudyError("Invalid date or time format. Use YYYY-MM-DD and HH:MM.", 400)

    track = str(payload.get("track") or "dsa").strip().lower()
    if track not in PREP_TRACKS:
        track = "dsa"

    try:
        duration_minutes = int(payload.get("duration_minutes", 60))
    except (TypeError, ValueError):
        duration_minutes = 60
    duration_minutes = max(15, min(240, duration_minutes))

    recurrence = str(payload.get("recurrence") or "none").strip().lower()
    if recurrence not in ("none", "weekly"):
        recurrence = "none"

    timezone_str = str(payload.get("timezone") or "Asia/Kolkata").strip()
    meeting_link = str(payload.get("meeting_link") or f"/group-study/rooms/{room_id}").strip()
    session_id = f"sess-{uuid.uuid4().hex[:10]}"
    now = _utc_now_iso()

    conn = _get_conn()
    try:
        room = conn.execute(
            "SELECT room_id FROM study_group_rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if not room:
            raise GroupStudyError("Study room not found.", 404)

        conn.execute(
            """
            INSERT INTO study_sessions (
                session_id, room_id, title, track, scheduled_date, start_time,
                duration_minutes, timezone, recurrence, meeting_link, created_by,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?)
            """,
            (
                session_id,
                room_id,
                title,
                track,
                scheduled_date,
                start_time,
                duration_minutes,
                timezone_str,
                recurrence,
                meeting_link,
                user_id,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM study_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return _serialize_session(dict(row))
    finally:
        conn.close()


def _serialize_session(sess: Dict[str, Any]) -> Dict[str, Any]:
    sess["google_calendar_url"] = build_google_calendar_url(sess)
    return sess


def list_study_sessions(room_id: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        if room_id:
            rows = conn.execute(
                "SELECT * FROM study_sessions WHERE room_id = ? ORDER BY scheduled_date ASC, start_time ASC",
                (room_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM study_sessions ORDER BY scheduled_date ASC, start_time ASC"
            ).fetchall()
        return [_serialize_session(dict(r)) for r in rows]
    finally:
        conn.close()


def build_google_calendar_url(sess: Dict[str, Any]) -> str:
    start_dt = datetime.strptime(f"{sess['scheduled_date']} {sess['start_time']}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(minutes=int(sess.get("duration_minutes", 60)))
    dates_param = f"{start_dt.strftime('%Y%m%dT%H%M%S')}/{end_dt.strftime('%Y%m%dT%H%M%S')}"
    params = {
        "action": "TEMPLATE",
        "text": f"[Prep Partner] {sess['title']}",
        "dates": dates_param,
        "details": f"Track: {sess['track']} | Room: {sess['room_id']} | Link: {sess.get('meeting_link', '')}",
        "location": sess.get("meeting_link", "Group Study Room"),
    }
    return "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode(params)


def export_session_ics(session_id: str) -> str:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM study_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if not row:
            raise GroupStudyError("Study session not found.", 404)
        sess = dict(row)
    finally:
        conn.close()

    start_dt = datetime.strptime(f"{sess['scheduled_date']} {sess['start_time']}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(minutes=int(sess["duration_minutes"]))
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Campus Placement Agent//Group Study Matcher//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{sess['session_id']}@campus-placement-agent",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART:{start_dt.strftime('%Y%m%dT%H%M%S')}",
        f"DTEND:{end_dt.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:[Prep Partner] {sess['title']}",
        f"DESCRIPTION:Track: {sess['track']} | Room: {sess['room_id']}",
        f"LOCATION:{sess['meeting_link']}",
        "STATUS:CONFIRMED",
    ]
    if sess.get("recurrence") == "weekly":
        lines.append("RRULE:FREQ=WEEKLY")
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return "\r\n".join(lines)


def submit_safety_report(reporter_user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    reported_user_id = str(payload.get("reported_user_id") or "").strip()
    category = str(payload.get("category") or "").strip().lower()
    if not reported_user_id:
        raise GroupStudyError("reported_user_id is required.", 400)
    if category not in REPORT_CATEGORIES:
        raise GroupStudyError(f"Invalid category. Must be one of {REPORT_CATEGORIES}.", 400)

    room_id = str(payload.get("room_id") or "").strip()
    details = str(payload.get("details") or "").strip()[:1000]
    report_id = f"rep-{uuid.uuid4().hex[:10]}"
    now = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO study_safety_reports (
                report_id, reporter_user_id, reported_user_id, room_id,
                category, details, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (report_id, reporter_user_id, reported_user_id, room_id, category, details, now),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "report_id": report_id,
        "reported_user_id": reported_user_id,
        "category": category,
        "status": "open",
        "created_at": now,
    }


def block_user(blocker_user_id: str, blocked_user_id: str) -> Dict[str, Any]:
    if not blocked_user_id or blocker_user_id == blocked_user_id:
        raise GroupStudyError("Invalid user to block.", 400)
    now = _utc_now_iso()
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO study_user_blocks (blocker_user_id, blocked_user_id, created_at)
            VALUES (?, ?, ?)
            """,
            (blocker_user_id, blocked_user_id, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {"blocker_user_id": blocker_user_id, "blocked_user_id": blocked_user_id, "blocked": True}


def submit_partner_feedback(reviewer_user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    reviewee_user_id = str(payload.get("reviewee_user_id") or "").strip()
    if not reviewee_user_id or reviewee_user_id == reviewer_user_id:
        raise GroupStudyError("Valid reviewee_user_id is required.", 400)

    def _clamp_rating(val: Any) -> int:
        try:
            n = int(val)
        except (TypeError, ValueError):
            raise GroupStudyError("Ratings must be integers between 1 and 5.", 400)
        return max(1, min(5, n))

    reliability = _clamp_rating(payload.get("reliability", 5))
    preparedness = _clamp_rating(payload.get("preparedness", 5))
    communication = _clamp_rating(payload.get("communication", 5))
    helpfulness = _clamp_rating(payload.get("helpfulness", 5))
    attended = 1 if payload.get("attended", True) else 0
    session_id = str(payload.get("session_id") or "").strip()
    comment = str(payload.get("comment") or "").strip()[:500]
    feedback_id = f"fb-{uuid.uuid4().hex[:10]}"
    now = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO study_partner_feedback (
                feedback_id, session_id, reviewer_user_id, reviewee_user_id,
                reliability, preparedness, communication, helpfulness,
                attended, comment, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                feedback_id,
                session_id,
                reviewer_user_id,
                reviewee_user_id,
                reliability,
                preparedness,
                communication,
                helpfulness,
                attended,
                comment,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "feedback_id": feedback_id,
        "reviewee_reputation": get_reputation_summary(reviewee_user_id),
    }
