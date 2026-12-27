import hashlib
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

VALID_REMINDER_MINUTES = frozenset({15, 30, 60, 120, 360, 720, 1440, 2880})
ICS_UID_DOMAIN = "campus-placement-agent.local"


def _build_stable_record_uid(prefix: str, record_id: Any, domain: str = ICS_UID_DOMAIN) -> str:
    """Build a deterministic RFC 5545 UID strictly from record_id without volatile timestamps."""
    raw_id = str(record_id or "").strip()
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_id).strip("-")
    if slug and slug == raw_id and len(slug) <= 48:
        return f"{prefix}-{slug}@{domain}"
    digest = hashlib.sha256(f"{prefix}|{raw_id}".encode("utf-8")).hexdigest()[:24]
    if slug:
        return f"{prefix}-{slug[:20]}-{digest[:12]}@{domain}"
    return f"{prefix}-{digest}@{domain}"


def _resolve_event_status(raw_status: Any = None, cancelled: Any = False) -> str:
    cleaned = str(raw_status or "").strip().lower()
    if bool(cancelled) or cleaned in {"cancelled", "canceled", "withdrawn"}:
        return "CANCELLED"
    return "CONFIRMED"


class ICSBuilderError(Exception):
    """Raised when calendar schedule inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def escape_ics_text(value: str) -> str:
    r"""
    Escapes text values per RFC 5545 Section 3.3.11:
      - Backslash -> \\
      - Semicolon -> \;
      - Comma     -> \,
      - Newlines  -> \n
    """
    text = str(value or "")
    text = text.replace("\\", "\\\\")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(";", "\\;")
    text = text.replace(",", "\\,")
    text = text.replace("\n", "\\n")
    return text


def fold_ics_line(line: str, max_octets: int = 75) -> str:
    """
    Folds long content lines at 75 octets per RFC 5545 Section 3.1
    using CRLF followed by a single linear whitespace character (SPACE).
    """
    encoded = line.encode("utf-8")
    if len(encoded) <= max_octets:
        return line

    chunks: List[str] = []
    current_chars: List[str] = []
    current_bytes = 0
    limit = max_octets

    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if current_bytes + ch_bytes > limit:
            chunks.append("".join(current_chars))
            current_chars = [ch]
            current_bytes = ch_bytes
            # Continuation lines include a leading SPACE octet
            limit = max_octets - 1
        else:
            current_chars.append(ch)
            current_bytes += ch_bytes

    if current_chars:
        chunks.append("".join(current_chars))

    return "\r\n ".join(chunks)


def _format_utc_timestamp(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_dt.strftime("%Y%m%dT%H%M%SZ")


def _format_local_datetime(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")


def _format_trigger_duration(minutes_before: int) -> str:
    """Formats positive minutes-before offset into RFC 5545 negative DURATION (e.g., -PT24H, -PT1H)."""
    mins = abs(int(minutes_before))
    if mins % 1440 == 0:
        return f"-P{mins // 1440}D"
    if mins % 60 == 0:
        return f"-PT{mins // 60}H"
    return f"-PT{mins}M"


def _parse_iso_date(raw_date: str, field_label: str) -> date:
    cleaned = (raw_date or "").strip()
    if not cleaned:
        raise ICSBuilderError(f"{field_label} is required.")
    try:
        return date.fromisoformat(cleaned[:10])
    except ValueError as exc:
        raise ICSBuilderError(f"{field_label} must be in YYYY-MM-DD format.") from exc


def _parse_hhmm_time(raw_time: str, default_time: time) -> time:
    cleaned = (raw_time or "").strip()
    if not cleaned:
        return default_time
    parts = cleaned.split(":")
    if len(parts) != 2:
        raise ICSBuilderError("Time must be formatted as HH:MM (24-hour clock).")
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        return time(hour=hour, minute=minute)
    except ValueError as exc:
        raise ICSBuilderError("Invalid hour or minute in time field.") from exc


def normalize_schedule_request(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ICSBuilderError("Invalid calendar schedule payload.")

    raw_drives = payload.get("drives") or []
    if not isinstance(raw_drives, list) or len(raw_drives) == 0:
        raise ICSBuilderError("Please add at least one company drive date.")

    normalized_drives: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_drives, start=1):
        if not isinstance(item, dict):
            raise ICSBuilderError(f"Drive entry #{idx} must be a valid object.")
        company = (item.get("company") or "").strip()
        if not company:
            raise ICSBuilderError(f"Drive entry #{idx} is missing a company name.")

        round_name = (item.get("round_name") or "Campus Placement Drive").strip()
        drive_date = _parse_iso_date(item.get("drive_date", ""), f"Drive date for {company}")
        drive_time = _parse_hhmm_time(item.get("drive_time", "09:30"), time(9, 30))
        duration_mins = int(item.get("duration_minutes") or 90)
        if not (15 <= duration_mins <= 720):
            raise ICSBuilderError("Drive event duration must be between 15 and 720 minutes.")

        location = (item.get("location") or "Campus Placement Cell / Online Portal").strip()
        notes = (item.get("notes") or "").strip()
        raw_id = item.get("id") or item.get("record_id") or item.get("drive_id")
        record_id = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else ""

        raw_seq = item.get("sequence", payload.get("sequence", 0))
        try:
            sequence = int(raw_seq or 0)
        except (TypeError, ValueError) as exc:
            raise ICSBuilderError(f"Sequence for {company} must be a non-negative integer.") from exc
        if sequence < 0:
            raise ICSBuilderError(f"Sequence for {company} cannot be negative.")

        status = _resolve_event_status(
            item.get("status"),
            cancelled=item.get("cancelled") or item.get("is_cancelled"),
        )

        normalized_drives.append(
            {
                "id": record_id,
                "row_index": idx,
                "company": company[:120],
                "round_name": round_name[:120],
                "drive_date": drive_date,
                "drive_time": drive_time,
                "duration_minutes": duration_mins,
                "location": location[:180],
                "notes": notes[:1000],
                "sequence": sequence,
                "status": status,
            }
        )

    normalized_drives.sort(key=lambda d: (d["drive_date"], d["drive_time"]))

    try:
        daily_study_hours = float(payload.get("daily_study_hours", 2.0))
    except (TypeError, ValueError) as exc:
        raise ICSBuilderError("Daily study hours must be a valid number.") from exc

    if not (0.0 <= daily_study_hours <= 12.0):
        raise ICSBuilderError("Daily study hours must be between 0 and 12 hours.")

    study_start_time = _parse_hhmm_time(payload.get("study_start_time", "19:00"), time(19, 0))

    raw_start = (payload.get("study_start_date") or "").strip()
    start_date = (
        _parse_iso_date(raw_start, "Study start date")
        if raw_start
        else datetime.now(timezone.utc).date()
    )

    last_drive_date = max(d["drive_date"] for d in normalized_drives)
    max_study_days = min(42, max(1, (last_drive_date - start_date).days + 1))

    raw_reminders = payload.get("reminder_minutes")
    if raw_reminders is None:
        reminder_offsets = [1440, 60]  # Default: 24h and 1h before
    elif isinstance(raw_reminders, list):
        reminder_offsets = []
        for r in raw_reminders:
            try:
                val = int(r)
            except (TypeError, ValueError) as exc:
                raise ICSBuilderError("Reminder offsets must be integer minute values.") from exc
            if val <= 0 or val > 10080:
                raise ICSBuilderError("Reminder offsets must be between 1 and 10080 minutes.")
            if val not in reminder_offsets:
                reminder_offsets.append(val)
    else:
        raise ICSBuilderError("reminder_minutes must be a list of integer minute offsets.")

    reminder_offsets.sort(reverse=True)

    try:
        study_sequence = int(payload.get("study_sequence", payload.get("sequence", 0)) or 0)
    except (TypeError, ValueError) as exc:
        raise ICSBuilderError("Study sequence must be a non-negative integer.") from exc
    if study_sequence < 0:
        raise ICSBuilderError("Study sequence cannot be negative.")

    return {
        "drives": normalized_drives,
        "daily_study_hours": daily_study_hours,
        "study_start_time": study_start_time,
        "study_start_date": start_date,
        "study_days_count": max_study_days if daily_study_hours > 0 else 0,
        "study_sequence": study_sequence,
        "reminder_offsets": reminder_offsets,
    }


def build_schedule_events(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Expands normalized user configuration into structured calendar events:
      1. Company Drive & OA Milestone events with configured VALARM reminders.
      2. Daily Placement Study Blocks leading up to the final drive date.
    """
    config = normalize_schedule_request(payload)
    events: List[Dict[str, Any]] = []

    # 1. Company Drive Events
    for drive in config["drives"]:
        start_dt = datetime.combine(drive["drive_date"], drive["drive_time"])
        end_dt = start_dt + timedelta(minutes=drive["duration_minutes"])
        summary = f"{drive['company']} — {drive['round_name']}"
        desc_lines = [
            f"Company: {drive['company']}",
            f"Round: {drive['round_name']}",
        ]
        if drive["notes"]:
            desc_lines.append(f"Prep Notes: {drive['notes']}")
        desc_lines.append("Generated by AI Campus Placement Agent (No OAuth required).")

        if drive["id"]:
            event_uid = _build_stable_record_uid("drive", drive["id"])
        else:
            fallback_key = f"drive|row:{drive['row_index']}|{drive['company'].lower()}"
            event_uid = _build_stable_record_uid("drive", fallback_key)

        events.append(
            {
                "uid": event_uid,
                "category": "COMPANY_DRIVE",
                "summary": summary,
                "start_dt": start_dt,
                "end_dt": end_dt,
                "location": drive["location"],
                "description": "\n".join(desc_lines),
                "status": drive["status"],
                "sequence": drive["sequence"],
                "record_sequence": drive["sequence"],
                "reminder_minutes": [] if drive["status"] == "CANCELLED" else list(config["reminder_offsets"]),
            }
        )

    # 2. Daily Study Blocks
    study_hours = config["daily_study_hours"]
    study_days = config["study_days_count"]
    if study_hours > 0 and study_days > 0:
        study_duration_mins = int(round(study_hours * 60))
        focus_rotation = [
            "DSA Patterns & Timed Coding Practice",
            "Core CS Revision (OS, DBMS, CN, OOPS)",
            "Resume Deep-Dive & STAR Behavioral Stories",
            "Company-Specific Mock Interview & Past Questions",
        ]
        for day_idx in range(study_days):
            current_day = config["study_start_date"] + timedelta(days=day_idx)
            # Find the next upcoming drive on or after current_day
            upcoming = [d for d in config["drives"] if d["drive_date"] >= current_day]
            next_target = upcoming[0]["company"] if upcoming else config["drives"][-1]["company"]
            focus_topic = focus_rotation[day_idx % len(focus_rotation)]

            start_dt = datetime.combine(current_day, config["study_start_time"])
            end_dt = start_dt + timedelta(minutes=study_duration_mins)

            # Omit start time from UID so rescheduling the study time updates rather than duplicates
            event_uid = _build_stable_record_uid("study", current_day.isoformat())

            events.append(
                {
                    "uid": event_uid,
                    "category": "STUDY_BLOCK",
                    "summary": f"Placement Prep ({next_target}): {focus_topic}",
                    "start_dt": start_dt,
                    "end_dt": end_dt,
                    "location": "Self-Study Desk",
                    "description": (
                        f"Daily {study_hours:g}h placement study block targeting {next_target}.\n"
                        f"Focus: {focus_topic}."
                    ),
                    "status": "CONFIRMED",
                    "sequence": config["study_sequence"],
                    "record_sequence": config["study_sequence"],
                    # Add primary short reminder (e.g., 15m or smallest configured <= 60m) for study blocks
                    "reminder_minutes": [
                        m for m in config["reminder_offsets"] if m <= 60
                    ][:1] or [15],
                }
            )

    events.sort(key=lambda e: e["start_dt"])
    return events


def generate_ics_calendar(
    payload: Dict[str, Any],
    dtstamp: Optional[datetime] = None,
    conn: Optional[Any] = None,
) -> str:
    """
    Serializes drive milestones and study blocks into a strict RFC 5545 compliant
    `.ics` calendar string with CRLF (`\r\n`) line endings and 75-octet line folding.
    """
    events = build_schedule_events(payload)
    if conn is not None:
        from utils.calendar_feed_service import resolve_event_sequences

        resolve_event_sequences(conn, events, student_id="schedule_builder")

    stamp_str = _format_utc_timestamp(dtstamp or datetime.now(timezone.utc))

    raw_lines: List[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Campus Placement Agent//Placement Schedule Exporter 1.0//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Campus Placement Drive & Study Schedule",
    ]

    for ev in events:
        status_val = ev.get("status", "CONFIRMED")
        seq_val = max(0, int(ev.get("sequence", 0)))
        raw_lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{ev['uid']}",
                f"DTSTAMP:{stamp_str}",
                f"DTSTART:{_format_local_datetime(ev['start_dt'])}",
                f"DTEND:{_format_local_datetime(ev['end_dt'])}",
                f"SUMMARY:{escape_ics_text(ev['summary'])}",
                f"LOCATION:{escape_ics_text(ev['location'])}",
                f"DESCRIPTION:{escape_ics_text(ev['description'])}",
                f"CATEGORIES:{ev['category']}",
                f"STATUS:{status_val}",
                f"SEQUENCE:{seq_val}",
            ]
        )

        if status_val != "CANCELLED":
            for offset_mins in ev.get("reminder_minutes", []):
                trigger = _format_trigger_duration(offset_mins)
                raw_lines.extend(
                    [
                        "BEGIN:VALARM",
                        "ACTION:DISPLAY",
                        f"TRIGGER:{trigger}",
                        f"DESCRIPTION:Reminder: {escape_ics_text(ev['summary'])}",
                        "END:VALARM",
                    ]
                )

        raw_lines.append("END:VEVENT")

    raw_lines.append("END:VCALENDAR")

    folded_lines = [fold_ics_line(line) for line in raw_lines]
    return "\r\n".join(folded_lines) + "\r\n"
