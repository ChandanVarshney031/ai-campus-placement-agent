import os
import sqlite3
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from config import Config
from db.connection import open_sqlite_connection

TIGHT_TRANSITION_BUFFER_MINUTES = 30

STAGE_PRIORITY_WEIGHTS: Dict[str, int] = {
    "final_hr": 5,
    "technical_interview": 4,
    "online_assessment": 3,
    "group_discussion": 2,
    "ppt_session": 1,
}

STAGE_LABELS: Dict[str, str] = {
    "final_hr": "Final / HR Interview",
    "technical_interview": "Technical Interview",
    "online_assessment": "Online Coding Assessment (OA)",
    "group_discussion": "Group Discussion (GD)",
    "ppt_session": "Pre-Placement Talk (PPT)",
}


class ScheduleClashError(Exception):
    """Raised when drive schedule inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _parse_iso_date(raw_val: str, label: str) -> date:
    cleaned = (raw_val or "").strip()
    if not cleaned:
        raise ScheduleClashError(f"{label} is required.")
    try:
        return date.fromisoformat(cleaned[:10])
    except ValueError as exc:
        raise ScheduleClashError(f"{label} must be formatted as YYYY-MM-DD.") from exc


def _parse_hhmm(raw_val: str, label: str) -> time:
    cleaned = (raw_val or "").strip()
    if not cleaned:
        raise ScheduleClashError(f"{label} is required.")
    parts = cleaned.split(":")
    if len(parts) != 2:
        raise ScheduleClashError(f"{label} must be formatted as HH:MM (24-hour clock).")
    try:
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError as exc:
        raise ScheduleClashError(f"Invalid hour or minute in {label}.") from exc


def _normalize_stage(raw_stage: str) -> str:
    normalized = (
        (raw_stage or "technical_interview")
        .strip()
        .lower()
        .replace("-", "_")
        .replace(" ", "_")
    )
    return normalized if normalized in STAGE_LABELS else "technical_interview"


def load_readonly_application_drives(
    user_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Optionally reads scheduled drive dates from `placement_applications` in strict
    read-only SQLite URI mode (`mode=ro`) if the table exists, without ever
    modifying existing tables.
    """
    target_db = db_path or Config.DATABASE_PATH
    if not target_db or not os.path.exists(target_db):
        return []

    abs_path = os.path.abspath(target_db)
    uri = f"file:{quote(abs_path)}?mode=ro"
    conn = open_sqlite_connection(uri, uri=True)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    imported: List[Dict[str, Any]] = []
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='placement_applications'"
        ).fetchone()
        if not has_table:
            return []

        cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(placement_applications)").fetchall()
        }
        if not {"company_name", "next_step_date"}.issubset(cols):
            return []

        query = "SELECT id, company_name, role_title, status, next_step_date FROM placement_applications WHERE next_step_date IS NOT NULL AND TRIM(next_step_date) != ''"
        params: List[Any] = []
        if user_id and "user_id" in cols:
            query += " AND user_id = ?"
            params.append(user_id)

        for idx, row in enumerate(conn.execute(query, params).fetchall(), start=1):
            raw_d = str(row["next_step_date"]).strip()[:10]
            try:
                date.fromisoformat(raw_d)
            except ValueError:
                continue
            imported.append(
                {
                    "event_id": f"app-drive-{row['id'] or idx}",
                    "company": str(row["company_name"]).strip(),
                    "round_name": str(row["role_title"] or row["status"] or "Campus Drive").strip(),
                    "stage": "technical_interview",
                    "drive_date": raw_d,
                    "start_time": "10:00",
                    "end_time": "11:30",
                    "mode": "Online / Campus",
                    "priority_tier": 2,
                }
            )
    finally:
        conn.close()

    return imported


def normalize_drive_events(raw_events: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_events, list) or len(raw_events) == 0:
        raise ScheduleClashError("Please add at least one scheduled company drive event.")

    normalized: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_events, start=1):
        if not isinstance(item, dict):
            raise ScheduleClashError(f"Drive event #{idx} must be an object.")

        company = str(item.get("company") or "").strip()
        if not company:
            raise ScheduleClashError(f"Drive event #{idx} is missing a company name.")

        round_name = str(item.get("round_name") or "Placement Round").strip()
        stage = _normalize_stage(str(item.get("stage") or "technical_interview"))
        drive_date = _parse_iso_date(str(item.get("drive_date") or ""), f"Date for {company}")
        start_t = _parse_hhmm(str(item.get("start_time") or ""), f"Start time for {company}")

        raw_end = str(item.get("end_time") or "").strip()
        if raw_end:
            end_t = _parse_hhmm(raw_end, f"End time for {company}")
            start_dt = datetime.combine(drive_date, start_t)
            end_dt = datetime.combine(drive_date, end_t)
        else:
            duration_mins = int(item.get("duration_minutes") or 60)
            if not (15 <= duration_mins <= 720):
                raise ScheduleClashError("Duration must be between 15 and 720 minutes.")
            start_dt = datetime.combine(drive_date, start_t)
            end_dt = start_dt + timedelta(minutes=duration_mins)

        if end_dt <= start_dt:
            raise ScheduleClashError(
                f"End time for {company} ({round_name}) must be after its start time."
            )

        try:
            priority_tier = int(item.get("priority_tier", 2))
        except (TypeError, ValueError) as exc:
            raise ScheduleClashError("Priority tier must be an integer (1=Dream, 2=Core, 3=Backup).") from exc
        priority_tier = max(1, min(3, priority_tier))

        mode = str(item.get("mode") or "Online Portal").strip()[:80]
        duration_minutes = int((end_dt - start_dt).total_seconds() // 60)

        normalized.append(
            {
                "event_id": str(item.get("event_id") or f"drv-{idx}"),
                "company": company[:120],
                "round_name": round_name[:120],
                "stage": stage,
                "stage_label": STAGE_LABELS[stage],
                "stage_weight": STAGE_PRIORITY_WEIGHTS[stage],
                "priority_tier": priority_tier,
                "mode": mode,
                "drive_date": drive_date.isoformat(),
                "start_time": start_dt.strftime("%H:%M"),
                "end_time": end_dt.strftime("%H:%M"),
                "start_dt": start_dt,
                "end_dt": end_dt,
                "duration_minutes": duration_minutes,
            }
        )

    normalized.sort(key=lambda e: (e["start_dt"], e["end_dt"], e["company"].lower()))
    return normalized


def _recommend_priority_resolution(
    first: Dict[str, Any],
    second: Dict[str, Any],
    conflict_type: str,
    minutes_metric: int,
) -> Dict[str, Any]:
    """
    Compares two colliding or tightly-coupled drive events and recommends
    which event to prioritize based on:
      1. User priority tier (Tier 1 Dream > Tier 2 Core > Tier 3 Backup)
      2. Round stage criticality (Final HR > Tech Interview > OA > GD > PPT)
      3. Shorter rescheduling flexibility
    """
    score_first = (4 - first["priority_tier"]) * 10 + first["stage_weight"]
    score_second = (4 - second["priority_tier"]) * 10 + second["stage_weight"]

    if score_first >= score_second:
        primary, secondary = first, second
    else:
        primary, secondary = second, first

    if conflict_type == "exact_collision":
        steps = [
            f"Prioritize **{primary['company']} ({primary['round_name']})** — higher priority tier / elimination stage.",
            f"Email the Training & Placement (T&P) Cell and {secondary['company']} coordinator immediately requesting an alternate slot for **{secondary['round_name']}** (overlapping by {minutes_metric} mins).",
            "Keep your resume, government ID, and stable wired/hotspot backup ready 20 minutes prior.",
        ]
    else:
        steps = [
            f"Tight transition buffer of **{minutes_metric} min(s)** (< {TIGHT_TRANSITION_BUFFER_MINUTES} mins) between **{first['company']}** (ends {first['end_time']}) and **{second['company']}** (starts {second['start_time']}).",
            f"Pre-login to **{second['company']}**'s assessment/meeting lobby and test audio/screen-share before {first['company']} begins.",
            f"Notify the {first['company']} proctor/panel politely at the start if you have a hard stop at {first['end_time']} for **{second['company']}**.",
        ]

    return {
        "recommended_primary_company": primary["company"],
        "recommended_primary_round": primary["round_name"],
        "secondary_company": secondary["company"],
        "secondary_round": secondary["round_name"],
        "steps": steps,
    }


def detect_schedule_clashes(
    raw_events: Any,
    buffer_minutes: int = TIGHT_TRANSITION_BUFFER_MINUTES,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Analyzes scheduled company drive intervals to detect:
      1. `exact_collision`: Overlapping intervals (`max(start1, start2) < min(end1, end2)`).
      2. `tight_transition`: Non-overlapping consecutive intervals on the same day separated
         by strictly less than `buffer_minutes` (`0 <= (start2 - end1) < 30` minutes).
    Also constructs proportional daily timeline tracks and placement countdown metrics.
    """
    events = normalize_drive_events(raw_events)
    today = reference_date or datetime.now(timezone.utc).date()

    conflicts: List[Dict[str, Any]] = []
    conflicted_event_ids: set[str] = set()
    tight_event_ids: set[str] = set()

    for i in range(len(events)):
        for j in range(i + 1, len(events)):
            ev1 = events[i]
            ev2 = events[j]

            # Intervals are sorted by start_dt; if ev2 starts on a later date, no further overlap/buffer issue
            if ev2["start_dt"].date() > ev1["end_dt"].date():
                break

            latest_start = max(ev1["start_dt"], ev2["start_dt"])
            earliest_end = min(ev1["end_dt"], ev2["end_dt"])
            overlap_mins = int((earliest_end - latest_start).total_seconds() // 60)

            if overlap_mins > 0:
                conflicted_event_ids.add(ev1["event_id"])
                conflicted_event_ids.add(ev2["event_id"])
                resolution = _recommend_priority_resolution(
                    ev1, ev2, "exact_collision", overlap_mins
                )
                conflicts.append(
                    {
                        "conflict_id": f"clash-{i + 1}-{j + 1}",
                        "type": "exact_collision",
                        "severity": "high",
                        "type_label": "Exact Time Collision",
                        "drive_date": ev1["drive_date"],
                        "overlap_minutes": overlap_mins,
                        "gap_minutes": 0,
                        "summary": (
                            f"{ev1['company']} ({ev1['start_time']}–{ev1['end_time']}) overlaps with "
                            f"{ev2['company']} ({ev2['start_time']}–{ev2['end_time']}) by {overlap_mins} min(s)."
                        ),
                        "event_a": {
                            "event_id": ev1["event_id"],
                            "company": ev1["company"],
                            "round_name": ev1["round_name"],
                            "time_window": f"{ev1['start_time']}–{ev1['end_time']}",
                        },
                        "event_b": {
                            "event_id": ev2["event_id"],
                            "company": ev2["company"],
                            "round_name": ev2["round_name"],
                            "time_window": f"{ev2['start_time']}–{ev2['end_time']}",
                        },
                        "resolution": resolution,
                    }
                )
            else:
                gap_mins = int((ev2["start_dt"] - ev1["end_dt"]).total_seconds() // 60)
                if 0 <= gap_mins < buffer_minutes:
                    tight_event_ids.add(ev1["event_id"])
                    tight_event_ids.add(ev2["event_id"])
                    resolution = _recommend_priority_resolution(
                        ev1, ev2, "tight_transition", gap_mins
                    )
                    conflicts.append(
                        {
                            "conflict_id": f"buffer-{i + 1}-{j + 1}",
                            "type": "tight_transition",
                            "severity": "medium",
                            "type_label": f"Tight Transition (< {buffer_minutes}m Buffer)",
                            "drive_date": ev1["drive_date"],
                            "overlap_minutes": 0,
                            "gap_minutes": gap_mins,
                            "summary": (
                                f"Only {gap_mins} min(s) buffer between {ev1['company']} (ends {ev1['end_time']}) "
                                f"and {ev2['company']} (starts {ev2['start_time']})."
                            ),
                            "event_a": {
                                "event_id": ev1["event_id"],
                                "company": ev1["company"],
                                "round_name": ev1["round_name"],
                                "time_window": f"{ev1['start_time']}–{ev1['end_time']}",
                            },
                            "event_b": {
                                "event_id": ev2["event_id"],
                                "company": ev2["company"],
                                "round_name": ev2["round_name"],
                                "time_window": f"{ev2['start_time']}–{ev2['end_time']}",
                            },
                            "resolution": resolution,
                        }
                    )

    # Group events into daily visual timeline tracks (08:00 to 21:00 = 780 mins scale)
    timeline_start_min = 8 * 60
    timeline_span_min = 13 * 60  # 08:00 -> 21:00
    events_by_day: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    serialized_events: List[Dict[str, Any]] = []
    for ev in events:
        if ev["event_id"] in conflicted_event_ids:
            status = "collision"
        elif ev["event_id"] in tight_event_ids:
            status = "tight_buffer"
        else:
            status = "clear"

        s_mins = ev["start_dt"].hour * 60 + ev["start_dt"].minute
        e_mins = ev["end_dt"].hour * 60 + ev["end_dt"].minute
        clamped_s = max(timeline_start_min, min(timeline_start_min + timeline_span_min, s_mins))
        clamped_e = max(clamped_s + 15, min(timeline_start_min + timeline_span_min, e_mins))

        left_pct = round(((clamped_s - timeline_start_min) / timeline_span_min) * 100.0, 2)
        width_pct = round(max(4.0, ((clamped_e - clamped_s) / timeline_span_min) * 100.0), 2)

        ev_date_obj = ev["start_dt"].date()
        days_until = (ev_date_obj - today).days

        clean_ev = {
            "event_id": ev["event_id"],
            "company": ev["company"],
            "round_name": ev["round_name"],
            "stage": ev["stage"],
            "stage_label": ev["stage_label"],
            "priority_tier": ev["priority_tier"],
            "mode": ev["mode"],
            "drive_date": ev["drive_date"],
            "start_time": ev["start_time"],
            "end_time": ev["end_time"],
            "duration_minutes": ev["duration_minutes"],
            "days_until": days_until,
            "status": status,
            "timeline_left_pct": left_pct,
            "timeline_width_pct": width_pct,
        }
        serialized_events.append(clean_ev)
        events_by_day[ev["drive_date"]].append(clean_ev)

    upcoming_events = [e for e in serialized_events if e["days_until"] >= 0]
    next_drive = upcoming_events[0] if upcoming_events else serialized_events[0]

    daily_timelines = [
        {
            "date": day_str,
            "day_label": date.fromisoformat(day_str).strftime("%a, %d %b %Y"),
            "has_conflict": any(x["status"] != "clear" for x in day_events),
            "events": day_events,
        }
        for day_str, day_events in sorted(events_by_day.items())
    ]

    exact_count = sum(1 for c in conflicts if c["type"] == "exact_collision")
    tight_count = sum(1 for c in conflicts if c["type"] == "tight_transition")

    return {
        "as_of_date": today.isoformat(),
        "buffer_threshold_minutes": buffer_minutes,
        "countdown": {
            "next_company": next_drive["company"],
            "next_round": next_drive["round_name"],
            "next_date": next_drive["drive_date"],
            "next_start_time": next_drive["start_time"],
            "days_remaining": max(0, next_drive["days_until"]),
        },
        "summary": {
            "total_drives": len(serialized_events),
            "exact_collisions": exact_count,
            "tight_transitions": tight_count,
            "total_alerts": len(conflicts),
        },
        "conflicts": conflicts,
        "daily_timelines": daily_timelines,
        "events": serialized_events,
    }


def render_clash_resolution_markdown(analysis: Dict[str, Any]) -> str:
    summary = analysis["summary"]
    cd = analysis["countdown"]
    lines: List[str] = [
        "# Campus Placement Drive Schedule & Conflict Resolution Plan",
        "",
        f"- **Next Scheduled Drive:** {cd['next_company']} — {cd['next_round']} on **{cd['next_date']} at {cd['next_start_time']}** ({cd['days_remaining']} day(s) remaining)",
        f"- **Total Scheduled Events:** {summary['total_drives']}",
        f"- **Exact Time Collisions:** {summary['exact_collisions']}",
        f"- **Tight Transitions (< {analysis['buffer_threshold_minutes']}m buffer):** {summary['tight_transitions']}",
        "",
        "## Detected Conflicts & Priority Resolution Steps",
        "",
    ]

    if not analysis["conflicts"]:
        lines.append("- No time collisions or tight transitions detected across your schedule.")
        lines.append("")
    else:
        for idx, c in enumerate(analysis["conflicts"], start=1):
            lines.append(f"### {idx}. [{c['type_label']}] {c['drive_date']}")
            lines.append(f"- **Conflict:** {c['summary']}")
            for step in c["resolution"]["steps"]:
                lines.append(f"  - {step}")
            lines.append("")

    lines.extend(
        [
            "## Full Chronological Schedule",
            "",
            "| Date | Time Window | Company | Round | Priority | Status |",
            "| :--- | :---: | :--- | :--- | :---: | :---: |",
        ]
    )
    for ev in analysis["events"]:
        lines.append(
            f"| {ev['drive_date']} | {ev['start_time']}–{ev['end_time']} | {ev['company']} | {ev['round_name']} | Tier {ev['priority_tier']} | `{ev['status']}` |"
        )
    lines.append("")
    return "\n".join(lines)
