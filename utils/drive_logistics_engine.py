import json
import os
import re
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

DRIVE_MODES: Dict[str, str] = {
    "on_campus": "On-Campus Placement Cell",
    "pool_campus": "Pool-Campus Host College",
    "off_campus_office": "Off-Campus Corporate Office / IT Park",
}

DRESS_CODE_OPTIONS: Dict[str, str] = {
    "business_formal": "Business Formal (Blazer / Full-Sleeve Shirt, Trousers, Formal Shoes)",
    "smart_business_casual": "Smart Business Casual (Collared Shirt, Chinos / Trousers)",
    "college_uniform": "Mandatory College Placement Uniform & Blazer",
}

BASE_PACKING_ITEMS: List[Dict[str, str]] = [
    {
        "id": "college_id",
        "label": "College Photo ID Card & Hall Ticket / Gate Pass Printout",
        "category": "Identity & Entry",
    },
    {
        "id": "govt_id",
        "label": "Original Government Photo ID (Aadhaar / PAN / Passport) + 2 Photocopies",
        "category": "Identity & Entry",
    },
    {
        "id": "printed_resumes",
        "label": "4–5 Clean Single-Column Printed Resume Copies in a Folder",
        "category": "Documents",
    },
    {
        "id": "passport_photos",
        "label": "4 Recent Passport-Size Color Photographs",
        "category": "Documents",
    },
    {
        "id": "marksheets_folder",
        "label": "10th, 12th & All Semester Marksheets (Originals + Self-Attested Copies)",
        "category": "Documents",
    },
    {
        "id": "laptop_charger",
        "label": "Fully Charged Laptop, Power Adapter & Phone Charger / Power Bank",
        "category": "Tech & Gear",
    },
    {
        "id": "stationery_water",
        "label": "2 Blue/Black Pens, Notepad, Water Bottle & Light Snack",
        "category": "Essentials",
    },
]


class DriveLogisticsError(Exception):
    """Raised when drive logistics inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_logistics_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drive_logistics_plans (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            venue_name TEXT NOT NULL,
            venue_address TEXT NOT NULL DEFAULT '',
            drive_mode TEXT NOT NULL,
            dress_code TEXT NOT NULL,
            drive_date TEXT NOT NULL,
            reporting_time TEXT NOT NULL,
            commute_minutes INTEGER NOT NULL,
            buffer_minutes INTEGER NOT NULL,
            morning_prep_minutes INTEGER NOT NULL,
            transport_mode TEXT NOT NULL DEFAULT '',
            checklist_json TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_drive_logistics_user ON drive_logistics_plans(user_id)"
    )
    existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(drive_logistics_plans)").fetchall()}
    from utils.sql_safety import build_alter_add_column_sql

    for col_name, col_def in (
        ("archived_at", "TEXT"),
        ("archived_season", "TEXT"),
        ("rollover_id", "TEXT"),
    ):
        if col_name not in existing_cols:
            conn.execute(
                build_alter_add_column_sql(
                    "drive_logistics_plans",
                    col_name,
                    col_def,
                    table_allowlist={"drive_logistics_plans"},
                    column_allowlist={"archived_at", "archived_season", "rollover_id"},
                )
            )
    return conn


def _parse_iso_date(raw_val: str) -> date:
    cleaned = (raw_val or "").strip()
    if not cleaned:
        raise DriveLogisticsError("Drive date is required.")
    try:
        return date.fromisoformat(cleaned[:10])
    except ValueError as exc:
        raise DriveLogisticsError("Drive date must be formatted as YYYY-MM-DD.") from exc


def _parse_hhmm(raw_val: str) -> time:
    cleaned = (raw_val or "").strip()
    if not cleaned:
        raise DriveLogisticsError("Reporting time is required.")
    parts = cleaned.split(":")
    if len(parts) != 2:
        raise DriveLogisticsError("Reporting time must be formatted as HH:MM (24-hour clock).")
    try:
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError as exc:
        raise DriveLogisticsError("Invalid hour or minute in reporting time.") from exc


def _parse_bounded_int(raw_val: Any, label: str, min_val: int, max_val: int, default: int) -> int:
    if raw_val is None or str(raw_val).strip() == "":
        return default
    try:
        num = int(raw_val)
    except (TypeError, ValueError) as exc:
        raise DriveLogisticsError(f"{label} must be an integer.") from exc
    if not (min_val <= num <= max_val):
        raise DriveLogisticsError(f"{label} must be between {min_val} and {max_val} minutes.")
    return num


def build_default_packing_checklist(
    drive_mode: str,
    dress_code: str,
    existing_items: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    checked_lookup: Dict[str, bool] = {}
    if isinstance(existing_items, list):
        for entry in existing_items:
            if isinstance(entry, dict) and entry.get("id"):
                checked_lookup[str(entry["id"])] = bool(entry.get("checked", False))

    items: List[Dict[str, Any]] = [
        {
            "id": item["id"],
            "label": item["label"],
            "category": item["category"],
            "checked": checked_lookup.get(item["id"], False),
        }
        for item in BASE_PACKING_ITEMS
    ]

    if drive_mode in ("pool_campus", "off_campus_office"):
        items.append(
            {
                "id": "transit_pass",
                "label": "Cab/Metro Booking Screenshot, Offline Venue Map & Emergency T&P Contact",
                "category": "Travel & Transit",
                "checked": checked_lookup.get("transit_pass", False),
            }
        )

    dress_label = DRESS_CODE_OPTIONS.get(dress_code, DRESS_CODE_OPTIONS["business_formal"])
    items.append(
        {
            "id": "attire_ready",
            "label": f"Ironed Attire Ready Night Before: {dress_label}",
            "category": "Dress Code",
            "checked": checked_lookup.get("attire_ready", False),
        }
    )

    return items


def compute_logistics_timeline(
    drive_date_obj: date,
    reporting_t: time,
    commute_minutes: int,
    buffer_minutes: int,
    morning_prep_minutes: int,
) -> Dict[str, Any]:
    """
    Calculates backward milestone timestamps from the official reporting deadline:
      - `gate_arrival_dt`  = `reporting_dt - 15 mins` (security / auditorium check-in)
      - `departure_dt`     = `reporting_dt - (commute_minutes + buffer_minutes)`
      - `wake_up_dt`       = `departure_dt - morning_prep_minutes`
    Handles early-morning schedules where wake-up crosses midnight cleanly.
    """
    reporting_dt = datetime.combine(drive_date_obj, reporting_t)
    gate_arrival_dt = reporting_dt - timedelta(minutes=15)
    total_transit_minutes = commute_minutes + buffer_minutes
    departure_dt = reporting_dt - timedelta(minutes=total_transit_minutes)
    wake_up_dt = departure_dt - timedelta(minutes=morning_prep_minutes)

    wake_up_prefix = (
        f"{wake_up_dt.strftime('%d %b')} "
        if wake_up_dt.date() < drive_date_obj
        else ""
    )
    departure_prefix = (
        f"{departure_dt.strftime('%d %b')} "
        if departure_dt.date() < drive_date_obj
        else ""
    )

    return {
        "reporting_time": reporting_dt.strftime("%H:%M"),
        "reporting_display": reporting_dt.strftime("%I:%M %p"),
        "gate_arrival_time": gate_arrival_dt.strftime("%H:%M"),
        "gate_arrival_display": gate_arrival_dt.strftime("%I:%M %p"),
        "departure_time": departure_dt.strftime("%H:%M"),
        "departure_display": f"{departure_prefix}{departure_dt.strftime('%I:%M %p')}",
        "wake_up_time": wake_up_dt.strftime("%H:%M"),
        "wake_up_display": f"{wake_up_prefix}{wake_up_dt.strftime('%I:%M %p')}",
        "total_transit_minutes": total_transit_minutes,
        "total_lead_time_minutes": total_transit_minutes + morning_prep_minutes,
    }


def normalize_logistics_payload(
    payload: Dict[str, Any],
    existing_checklist: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise DriveLogisticsError("Invalid drive logistics payload.")

    company_name = str(payload.get("company_name") or "").strip()
    if not company_name:
        raise DriveLogisticsError("Company name is required.")

    venue_name = str(payload.get("venue_name") or "").strip()
    if not venue_name:
        raise DriveLogisticsError("Venue or campus name is required.")

    drive_mode = str(payload.get("drive_mode") or "pool_campus").strip().lower()
    if drive_mode not in DRIVE_MODES:
        drive_mode = "pool_campus"

    dress_code = str(payload.get("dress_code") or "business_formal").strip().lower()
    if dress_code not in DRESS_CODE_OPTIONS:
        dress_code = "business_formal"

    drive_date_obj = _parse_iso_date(str(payload.get("drive_date") or ""))
    reporting_t = _parse_hhmm(str(payload.get("reporting_time") or ""))

    commute_minutes = _parse_bounded_int(
        payload.get("commute_minutes"), "Commute duration", 0, 480, 45
    )
    buffer_minutes = _parse_bounded_int(
        payload.get("buffer_minutes"), "Traffic/transit buffer", 0, 240, 30
    )
    morning_prep_minutes = _parse_bounded_int(
        payload.get("morning_prep_minutes"), "Morning prep duration", 15, 240, 60
    )

    timeline = compute_logistics_timeline(
        drive_date_obj=drive_date_obj,
        reporting_t=reporting_t,
        commute_minutes=commute_minutes,
        buffer_minutes=buffer_minutes,
        morning_prep_minutes=morning_prep_minutes,
    )

    incoming_checklist = payload.get("checklist")
    checklist = build_default_packing_checklist(
        drive_mode=drive_mode,
        dress_code=dress_code,
        existing_items=incoming_checklist if isinstance(incoming_checklist, list) else existing_checklist,
    )

    packed_count = sum(1 for c in checklist if c.get("checked"))

    return {
        "company_name": company_name[:120],
        "venue_name": venue_name[:160],
        "venue_address": str(payload.get("venue_address") or "").strip()[:240],
        "drive_mode": drive_mode,
        "drive_mode_label": DRIVE_MODES[drive_mode],
        "dress_code": dress_code,
        "dress_code_label": DRESS_CODE_OPTIONS[dress_code],
        "drive_date": drive_date_obj.isoformat(),
        "reporting_time": reporting_t.strftime("%H:%M"),
        "commute_minutes": commute_minutes,
        "buffer_minutes": buffer_minutes,
        "morning_prep_minutes": morning_prep_minutes,
        "transport_mode": str(payload.get("transport_mode") or "Metro / Cab").strip()[:100],
        "notes": str(payload.get("notes") or "").strip()[:1000],
        "timeline": timeline,
        "checklist": checklist,
        "packed_count": packed_count,
        "total_checklist_items": len(checklist),
    }


def render_printable_itinerary_markdown(plan: Dict[str, Any]) -> str:
    tl = plan["timeline"]
    lines: List[str] = [
        f"# Campus Drive Travel & Venue Logistics Itinerary — {plan['company_name']}",
        "",
        f"- **Drive Date:** {plan['drive_date']}",
        f"- **Venue:** {plan['venue_name']} ({plan['drive_mode_label']})",
    ]
    if plan.get("venue_address"):
        lines.append(f"- **Address / Landmark:** {plan['venue_address']}")
    lines.extend(
        [
            f"- **Transport Mode:** {plan['transport_mode']}",
            f"- **Dress Code:** {plan['dress_code_label']}",
            "",
            "## Day-Of Schedule & Time Buffers",
            "",
            "| Milestone | Recommended Time | Details |",
            "| :--- | :---: | :--- |",
            f"| **Wake-Up Alarm** | **{tl['wake_up_display']}** | Allows {plan['morning_prep_minutes']} mins for morning prep & breakfast |",
            f"| **Leave Home / Hostel** | **{tl['departure_display']}** | {plan['commute_minutes']}m commute + {plan['buffer_minutes']}m traffic buffer ({plan['transport_mode']}) |",
            f"| **Reach Venue Gate** | **{tl['gate_arrival_display']}** | 15-minute security & registration buffer |",
            f"| **Official Reporting Deadline** | **{tl['reporting_display']}** | Auditorium / Pre-Placement Check-in |",
            "",
            "## Drive-Day Packing Checklist",
            "",
        ]
    )

    for item in plan["checklist"]:
        box = "[x]" if item.get("checked") else "[ ]"
        lines.append(f"- {box} **[{item['category']}]** {item['label']}")

    if plan.get("notes"):
        lines.extend(["", "## Additional Notes", "", plan["notes"]])

    lines.append("")
    return "\n".join(lines)


def _serialize_plan_row(row: sqlite3.Row) -> Dict[str, Any]:
    raw = dict(row)
    stored_checklist = json.loads(raw.pop("checklist_json", "[]"))
    normalized = normalize_logistics_payload(
        {
            "company_name": raw["company_name"],
            "venue_name": raw["venue_name"],
            "venue_address": raw["venue_address"],
            "drive_mode": raw["drive_mode"],
            "dress_code": raw["dress_code"],
            "drive_date": raw["drive_date"],
            "reporting_time": raw["reporting_time"],
            "commute_minutes": raw["commute_minutes"],
            "buffer_minutes": raw["buffer_minutes"],
            "morning_prep_minutes": raw["morning_prep_minutes"],
            "transport_mode": raw["transport_mode"],
            "notes": raw["notes"],
            "checklist": stored_checklist,
        }
    )
    normalized["id"] = raw["id"]
    normalized["created_at"] = raw["created_at"]
    normalized["updated_at"] = raw["updated_at"]
    normalized["markdown_itinerary"] = render_printable_itinerary_markdown(normalized)
    return normalized


def create_logistics_plan(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    clean = normalize_logistics_payload(payload)
    plan_id = f"logi-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_logistics_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO drive_logistics_plans (
                id, user_id, company_name, venue_name, venue_address, drive_mode, dress_code,
                drive_date, reporting_time, commute_minutes, buffer_minutes, morning_prep_minutes,
                transport_mode, checklist_json, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan_id,
                user_id,
                clean["company_name"],
                clean["venue_name"],
                clean["venue_address"],
                clean["drive_mode"],
                clean["dress_code"],
                clean["drive_date"],
                clean["reporting_time"],
                clean["commute_minutes"],
                clean["buffer_minutes"],
                clean["morning_prep_minutes"],
                clean["transport_mode"],
                json.dumps(clean["checklist"]),
                clean["notes"],
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM drive_logistics_plans WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        ).fetchone()
        return _serialize_plan_row(row)
    finally:
        conn.close()


def list_logistics_plans(
    user_id: str,
    db_path: Optional[str] = None,
    include_archived: bool = False,
) -> List[Dict[str, Any]]:
    conn = get_logistics_db_connection(db_path)
    try:
        archive_clause = "" if include_archived else " AND archived_at IS NULL"
        rows = conn.execute(
            "SELECT * FROM drive_logistics_plans WHERE user_id = ?" + archive_clause + " ORDER BY drive_date ASC, reporting_time ASC",
            (user_id,),
        ).fetchall()
        return [_serialize_plan_row(r) for r in rows]
    finally:
        conn.close()


def get_logistics_plan_by_id(
    user_id: str,
    plan_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_logistics_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM drive_logistics_plans WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        ).fetchone()
        if not row:
            raise DriveLogisticsError("Drive logistics plan not found.", status_code=404)
        return _serialize_plan_row(row)
    finally:
        conn.close()


def update_logistics_plan(
    user_id: str,
    plan_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_logistics_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM drive_logistics_plans WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        ).fetchone()
        if not existing:
            raise DriveLogisticsError("Drive logistics plan not found.", status_code=404)

        existing_checklist = json.loads(existing["checklist_json"] or "[]")
        merged = {
            "company_name": updates.get("company_name", existing["company_name"]),
            "venue_name": updates.get("venue_name", existing["venue_name"]),
            "venue_address": updates.get("venue_address", existing["venue_address"]),
            "drive_mode": updates.get("drive_mode", existing["drive_mode"]),
            "dress_code": updates.get("dress_code", existing["dress_code"]),
            "drive_date": updates.get("drive_date", existing["drive_date"]),
            "reporting_time": updates.get("reporting_time", existing["reporting_time"]),
            "commute_minutes": updates.get("commute_minutes", existing["commute_minutes"]),
            "buffer_minutes": updates.get("buffer_minutes", existing["buffer_minutes"]),
            "morning_prep_minutes": updates.get(
                "morning_prep_minutes", existing["morning_prep_minutes"]
            ),
            "transport_mode": updates.get("transport_mode", existing["transport_mode"]),
            "notes": updates.get("notes", existing["notes"]),
            "checklist": updates.get("checklist", existing_checklist),
        }
        clean = normalize_logistics_payload(merged, existing_checklist=existing_checklist)
        now_iso = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            UPDATE drive_logistics_plans
            SET company_name = ?, venue_name = ?, venue_address = ?, drive_mode = ?, dress_code = ?,
                drive_date = ?, reporting_time = ?, commute_minutes = ?, buffer_minutes = ?,
                morning_prep_minutes = ?, transport_mode = ?, checklist_json = ?, notes = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean["company_name"],
                clean["venue_name"],
                clean["venue_address"],
                clean["drive_mode"],
                clean["dress_code"],
                clean["drive_date"],
                clean["reporting_time"],
                clean["commute_minutes"],
                clean["buffer_minutes"],
                clean["morning_prep_minutes"],
                clean["transport_mode"],
                json.dumps(clean["checklist"]),
                clean["notes"],
                now_iso,
                plan_id,
                user_id,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM drive_logistics_plans WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        ).fetchone()
        return _serialize_plan_row(updated)
    finally:
        conn.close()


def delete_logistics_plan(
    user_id: str,
    plan_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_logistics_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM drive_logistics_plans WHERE id = ? AND user_id = ?",
            (plan_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()
