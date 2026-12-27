import os
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from config import Config
from db.connection import open_sqlite_connection

DAYS_OF_WEEK: List[Dict[str, Any]] = [
    {"index": 0, "name": "Monday", "is_weekend": False},
    {"index": 1, "name": "Tuesday", "is_weekend": False},
    {"index": 2, "name": "Wednesday", "is_weekend": False},
    {"index": 3, "name": "Thursday", "is_weekend": False},
    {"index": 4, "name": "Friday", "is_weekend": False},
    {"index": 5, "name": "Saturday", "is_weekend": True},
    {"index": 6, "name": "Sunday", "is_weekend": True},
]

PREP_TRACKS: Dict[str, Dict[str, Any]] = {
    "dsa": {
        "label": "DSA & Coding Patterns",
        "focus_topics": [
            "Sliding Window & Two Pointers Drill",
            "Binary Search on Answer & Sorting",
            "Trees, BSTs & Recursion Patterns",
            "Graphs (BFS/DFS, Topo Sort, Shortest Path)",
            "1D/2D Dynamic Programming & Memoization",
            "Stacks, Heaps & Greedy Intervals",
        ],
    },
    "core_cs": {
        "label": "Core CS (OS, DBMS, CN, OOP)",
        "focus_topics": [
            "DBMS Indexing, Normalization & ACID Transactions",
            "OS Processes, Threads, Locks & Deadlocks",
            "Computer Networks (HTTP/HTTPS, TCP/IP, DNS)",
            "OOP Design Patterns & SOLID Refactoring",
        ],
    },
    "aptitude": {
        "label": "Quantitative & Logical Aptitude",
        "focus_topics": [
            "Percentages, Profit/Loss & Ratio Speed Drill",
            "Probability, Permutations & Combinations",
            "Data Interpretation & Logical Puzzles",
        ],
    },
    "mock_interview": {
        "label": "Mock Interviews & STAR / Resume Prep",
        "focus_topics": [
            "Timed 45-Min Peer Mock Coding Interview",
            "Behavioral STAR Story & Project Deep-Dive",
            "Resume XYZ Bullet & System Design Review",
        ],
    },
}


class StudyPlannerError(Exception):
    """Raised when weekly study planner constraints fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_study_planner_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_study_blocks (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            day_index INTEGER NOT NULL,
            day_name TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            track_key TEXT NOT NULL,
            track_label TEXT NOT NULL,
            topic_title TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_weekly_study_user ON weekly_study_blocks(user_id, day_index, start_time)"
    )
    return conn


def _parse_bounded_float(raw: Any, label: str, low: float, high: float, default: float) -> float:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise StudyPlannerError(f"{label} must be a valid number.") from exc
    if not (low <= val <= high):
        raise StudyPlannerError(f"{label} must be between {low} and {high}.")
    return val


def _parse_block_minutes(raw: Any) -> int:
    if raw is None or str(raw).strip() == "":
        return 60
    try:
        mins = int(raw)
    except (TypeError, ValueError) as exc:
        raise StudyPlannerError("Block duration must be an integer between 45 and 90 minutes.") from exc
    if not (45 <= mins <= 90):
        raise StudyPlannerError("Focused study blocks must be between 45 and 90 minutes.")
    return mins


def _parse_start_hour(raw: Any, default_hour: int) -> int:
    if raw is None or str(raw).strip() == "":
        return default_hour
    text = str(raw).strip()
    if ":" in text:
        text = text.split(":", 1)[0]
    try:
        hr = int(text)
    except ValueError as exc:
        raise StudyPlannerError("Start hour must be an integer between 5 and 22.") from exc
    if not (5 <= hr <= 22):
        raise StudyPlannerError("Start hour must be between 05:00 and 22:00.")
    return hr


def _format_minutes_hhmm(total_minutes: int) -> str:
    wrapped = total_minutes % (24 * 60)
    hh = wrapped // 60
    mm = wrapped % 60
    return f"{hh:02d}:{mm:02d}"


def _build_weighted_track_sequence(weights: Dict[str, int], total_slots: int) -> List[str]:
    clean_weights = {
        k: max(0, int(weights.get(k, 0)))
        for k in PREP_TRACKS.keys()
    }
    weight_sum = sum(clean_weights.values())
    if weight_sum <= 0:
        clean_weights = {"dsa": 45, "core_cs": 25, "aptitude": 15, "mock_interview": 15}
        weight_sum = 100

    # Smooth proportional round-robin (Sainte-Laguë / deficit-based scheduling)
    counts = {k: 0 for k in PREP_TRACKS.keys()}
    sequence: List[str] = []
    for step in range(1, total_slots + 1):
        best_track = max(
            PREP_TRACKS.keys(),
            key=lambda k: (step * (clean_weights[k] / weight_sum)) - counts[k],
        )
        counts[best_track] += 1
        sequence.append(best_track)
    return sequence


def generate_weekly_study_plan(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Allocates a student's available weekday and weekend study hours into focused
    45–90 minute blocks across DSA, Core CS, Aptitude, and Mock Interviews,
    persisting the resulting timetable to `weekly_study_blocks`.
    """
    if not isinstance(payload, dict):
        raise StudyPlannerError("Invalid study planner configuration payload.")

    weekday_hours = _parse_bounded_float(
        payload.get("weekday_hours_per_day"), "Weekday hours per day", 0.0, 8.0, 2.0
    )
    weekend_hours = _parse_bounded_float(
        payload.get("weekend_hours_per_day"), "Weekend hours per day", 0.0, 12.0, 4.0
    )
    block_minutes = _parse_block_minutes(payload.get("block_minutes"))
    weekday_start_hr = _parse_start_hour(payload.get("weekday_start_hour"), 18)
    weekend_start_hr = _parse_start_hour(payload.get("weekend_start_hour"), 10)
    break_minutes = 15

    weights = {
        "dsa": int(_parse_bounded_float(payload.get("weight_dsa"), "DSA weight", 0, 100, 45)),
        "core_cs": int(_parse_bounded_float(payload.get("weight_core_cs"), "Core CS weight", 0, 100, 25)),
        "aptitude": int(_parse_bounded_float(payload.get("weight_aptitude"), "Aptitude weight", 0, 100, 15)),
        "mock_interview": int(_parse_bounded_float(payload.get("weight_mock"), "Mock weight", 0, 100, 15)),
    }

    day_slot_counts: List[Tuple[Dict[str, Any], int]] = []
    total_slots = 0
    for day in DAYS_OF_WEEK:
        avail_mins = int(round((weekend_hours if day["is_weekend"] else weekday_hours) * 60))
        slots = avail_mins // block_minutes
        day_slot_counts.append((day, slots))
        total_slots += slots

    if total_slots == 0:
        raise StudyPlannerError(
            "Available study hours are too low to fit at least one focused block. Increase weekday or weekend hours."
        )

    track_sequence = _build_weighted_track_sequence(weights, total_slots)
    topic_cursors = {k: 0 for k in PREP_TRACKS.keys()}
    now_iso = datetime.now(timezone.utc).isoformat()

    generated_rows: List[Tuple[Any, ...]] = []
    seq_idx = 0

    for day, slot_count in day_slot_counts:
        cursor_minutes = (weekend_start_hr if day["is_weekend"] else weekday_start_hr) * 60
        for _ in range(slot_count):
            t_key = track_sequence[seq_idx]
            seq_idx += 1
            track_meta = PREP_TRACKS[t_key]
            topics = track_meta["focus_topics"]
            topic_title = topics[topic_cursors[t_key] % len(topics)]
            topic_cursors[t_key] += 1

            start_str = _format_minutes_hhmm(cursor_minutes)
            end_str = _format_minutes_hhmm(cursor_minutes + block_minutes)
            cursor_minutes += block_minutes + break_minutes

            generated_rows.append(
                (
                    f"blk-{uuid.uuid4().hex[:12]}",
                    user_id,
                    day["index"],
                    day["name"],
                    start_str,
                    end_str,
                    block_minutes,
                    t_key,
                    track_meta["label"],
                    topic_title,
                    0,
                    now_iso,
                )
            )

    conn = get_study_planner_db_connection(db_path)
    try:
        conn.execute("DELETE FROM weekly_study_blocks WHERE user_id = ?", (user_id,))
        conn.executemany(
            """
            INSERT INTO weekly_study_blocks (
                id, user_id, day_index, day_name, start_time, end_time,
                duration_minutes, track_key, track_label, topic_title,
                completed, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            generated_rows,
        )
        conn.commit()
    finally:
        conn.close()

    return get_weekly_study_timetable(user_id=user_id, db_path=db_path)


def get_weekly_study_timetable(
    user_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_study_planner_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM weekly_study_blocks
            WHERE user_id = ?
            ORDER BY day_index ASC, start_time ASC
            """,
            (user_id,),
        ).fetchall()
        blocks = [dict(r) for r in rows]
    finally:
        conn.close()

    for b in blocks:
        b["completed"] = bool(b["completed"])

    total_blocks = len(blocks)
    completed_blocks = sum(1 for b in blocks if b["completed"])
    total_minutes = sum(int(b["duration_minutes"]) for b in blocks)
    total_hours = round(total_minutes / 60.0, 2)

    track_minutes: Dict[str, int] = {k: 0 for k in PREP_TRACKS.keys()}
    for b in blocks:
        tk = b["track_key"]
        track_minutes[tk] = track_minutes.get(tk, 0) + int(b["duration_minutes"])

    by_day: List[Dict[str, Any]] = []
    for day in DAYS_OF_WEEK:
        day_blocks = [b for b in blocks if int(b["day_index"]) == day["index"]]
        by_day.append(
            {
                "day_index": day["index"],
                "day_name": day["name"],
                "is_weekend": day["is_weekend"],
                "block_count": len(day_blocks),
                "total_minutes": sum(int(b["duration_minutes"]) for b in day_blocks),
                "blocks": day_blocks,
            }
        )

    return {
        "summary": {
            "total_blocks": total_blocks,
            "completed_blocks": completed_blocks,
            "completion_pct": round((completed_blocks / total_blocks) * 100.0, 1) if total_blocks else 0.0,
            "total_minutes": total_minutes,
            "total_hours": total_hours,
            "track_hours": {k: round(v / 60.0, 2) for k, v in track_minutes.items()},
        },
        "days": by_day,
        "blocks": blocks,
    }


def toggle_study_block_completion(
    user_id: str,
    block_id: str,
    completed: Optional[bool] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_study_planner_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM weekly_study_blocks WHERE id = ? AND user_id = ?",
            (block_id, user_id),
        ).fetchone()
        if not existing:
            raise StudyPlannerError("Study block not found.", status_code=404)

        new_val = (1 - int(existing["completed"])) if completed is None else (1 if completed else 0)
        conn.execute(
            "UPDATE weekly_study_blocks SET completed = ? WHERE id = ? AND user_id = ?",
            (new_val, block_id, user_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM weekly_study_blocks WHERE id = ? AND user_id = ?",
            (block_id, user_id),
        ).fetchone()
        item = dict(updated)
        item["completed"] = bool(item["completed"])
        return item
    finally:
        conn.close()


def export_weekly_study_timetable(
    timetable: Dict[str, Any],
    export_format: str = "markdown",
    reference_monday: Optional[date] = None,
) -> Tuple[str, str, str]:
    clean_fmt = (export_format or "markdown").strip().lower()
    s = timetable["summary"]

    if clean_fmt in ("md", "markdown"):
        lines: List[str] = [
            "# Weekly Campus Placement Study Timetable",
            "",
            f"- **Total Focused Blocks:** {s['total_blocks']} ({s['total_hours']} hours/week)",
            f"- **Completed Progress:** {s['completed_blocks']} / {s['total_blocks']} ({s['completion_pct']}%)",
            f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
        ]
        for day in timetable["days"]:
            lines.append(f"## {day['day_name']} ({day['total_minutes']} mins)")
            if not day["blocks"]:
                lines.append("- _Rest / Buffer Day_")
            else:
                for b in day["blocks"]:
                    mark = "x" if b["completed"] else " "
                    lines.append(
                        f"- [{mark}] **{b['start_time']}–{b['end_time']}** ({b['duration_minutes']}m) | `{b['track_label']}` — {b['topic_title']}"
                    )
            lines.append("")

        return (
            "\n".join(lines),
            "text/markdown; charset=utf-8",
            "weekly_placement_study_plan.md",
        )

    if clean_fmt == "ics":
        today = reference_monday or datetime.now(timezone.utc).date()
        # Anchor to upcoming Monday if today is not Monday
        days_until_monday = (7 - today.weekday()) % 7
        week_monday = today + timedelta(days=days_until_monday)
        dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        ics_lines: List[str] = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//AI Campus Placement Agent//Weekly Study Planner//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
        ]

        for b in timetable.get("blocks", []):
            event_date = week_monday + timedelta(days=int(b["day_index"]))
            sh, sm = [int(p) for p in b["start_time"].split(":")]
            eh, em = [int(p) for p in b["end_time"].split(":")]
            dtstart = datetime.combine(event_date, time(sh, sm)).strftime("%Y%m%dT%H%M%S")
            dtend = datetime.combine(event_date, time(eh, em)).strftime("%Y%m%dT%H%M%S")

            summary = f"[{b['track_label']}] {b['topic_title']}"
            description = (
                f"Focused {b['duration_minutes']}-minute placement prep session on {b['day_name']}."
            )
            ics_lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{b['id']}@campus-placement-agent",
                    f"DTSTAMP:{dtstamp}",
                    f"DTSTART:{dtstart}",
                    f"DTEND:{dtend}",
                    f"SUMMARY:{summary}",
                    f"DESCRIPTION:{description}",
                    f"STATUS:{'CANCELLED' if b.get('is_cancelled') else 'CONFIRMED'}",
                    f"SEQUENCE:{max(0, int(b.get('sequence') or 0))}",
                    "RRULE:FREQ=WEEKLY;COUNT=4",
                    "END:VEVENT",
                ]
            )

        ics_lines.append("END:VCALENDAR")
        ics_lines.append("")
        return (
            "\r\n".join(ics_lines),
            "text/calendar; charset=utf-8",
            "weekly_placement_study_plan.ics",
        )

    raise StudyPlannerError("Export format must be either 'markdown' or 'ics'.")
