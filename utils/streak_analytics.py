import json
import os
import sqlite3
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from utils.user_timezone_service import get_user_reference_date, get_user_timezone
from utils.utc_datetime import parse_utc_datetime, reference_date_for_timezone, utc_now, utc_today

from config import Config
from db.connection import open_sqlite_connection

DEFAULT_WEEKLY_GOALS: Dict[str, int] = {
    "analyses": 2,
    "practice_sessions": 3,
    "dsa_reviews": 4,
    "daily_checkins": 5,
}

CHECKIN_CATEGORIES: Dict[str, str] = {
    "dsa_coding": "DSA & Coding Practice",
    "core_cs": "Core CS Revision (OS / DBMS / CN / OOPS)",
    "mock_interview": "Mock Interview / STAR Stories",
    "group_discussion": "Group Discussion Practice",
    "resume_applications": "Resume Polish & Applications",
}


class StreakTrackerError(Exception):
    """Raised when streak check-in or weekly goal inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_rw_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """
    Opens a read-write connection solely for the dedicated `daily_prep_checkins`
    and `weekly_prep_goals` tables owned by this module.
    """
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_prep_checkins (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            checkin_date TEXT NOT NULL,
            category TEXT NOT NULL,
            minutes_spent INTEGER NOT NULL DEFAULT 30,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_checkins_user_date ON daily_prep_checkins(user_id, checkin_date)"
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_prep_goals (
            user_id TEXT PRIMARY KEY,
            goals_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def _open_readonly_connection(db_path: Optional[str] = None) -> Optional[sqlite3.Connection]:
    """
    Opens the existing SQLite database in strict read-only URI mode (`mode=ro`)
    so historical activity timestamps can be aggregated with zero risk of mutating
    existing application tables.
    """
    target_db = db_path or Config.DATABASE_PATH
    if not target_db or not os.path.exists(target_db):
        return None
    abs_path = os.path.abspath(target_db)
    uri = f"file:{quote(abs_path)}?mode=ro"
    conn = open_sqlite_connection(uri, uri=True)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def _parse_iso_day(raw_ts: Any, timezone_name: Optional[str] = None) -> Optional[date]:
    if not raw_ts:
        return None
    text = str(raw_ts).strip()
    if len(text) < 10:
        return None
    parsed_dt, has_time = parse_utc_datetime(text)
    if parsed_dt is not None:
        if has_time and timezone_name:
            return reference_date_for_timezone(parsed_dt, timezone_name=timezone_name)
        return parsed_dt.date()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _read_existing_activity_events(
    user_id: str,
    db_path: Optional[str] = None,
    timezone_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Inspects existing SQLite tables in read-only mode to collect activity timestamps
    across analyses, GD sessions, STAR stories, DSA progress, flashcards, referrals,
    and tracked applications. Gracefully skips any table that does not exist yet.
    """
    conn = _open_readonly_connection(db_path)
    if conn is None:
        return []

    events: List[Dict[str, Any]] = []
    # (table_name, timestamp_col, user_col_or_None, bucket_key, label)
    table_specs: List[Tuple[str, str, Optional[str], str, str]] = [
        ("analyses", "created_at", None, "analyses", "Resume & Company Analysis"),
        ("gd_practice_sessions", "created_at", None, "practice_sessions", "Group Discussion Practice"),
        ("star_stories", "updated_at", "user_id", "practice_sessions", "STAR Behavioral Story"),
        ("dsa_topic_progress", "updated_at", "user_id", "dsa_reviews", "DSA Topic Practice"),
        ("cs_flashcard_progress", "last_reviewed_at", "user_id", "dsa_reviews", "Core CS Flashcard Review"),
        ("referral_outreach", "updated_at", "user_id", "analyses", "Referral Outreach"),
        ("placement_applications", "updated_at", "user_id", "analyses", "Application Tracker Update"),
    ]

    try:
        existing_tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        from utils.sql_safety import (
            build_pragma_table_info_sql,
            build_select_sql,
            build_where_sql,
            require_valid_identifier,
        )

        allowed_tables = {spec[0] for spec in table_specs}

        for table_name, ts_col, user_col, bucket, label in table_specs:
            if table_name not in existing_tables:
                continue

            cols = {
                row["name"]
                for row in conn.execute(
                    build_pragma_table_info_sql(table_name, allowlist=allowed_tables)
                ).fetchall()
            }
            if ts_col not in cols:
                continue

            valid_ts = require_valid_identifier(ts_col, kind="column")
            # Exclude demo rows if `is_demo` column is present
            where_clauses = [valid_ts + " IS NOT NULL", "TRIM(" + valid_ts + ") != ''"]
            params: List[Any] = []
            if "is_demo" in cols:
                where_clauses.append("COALESCE(is_demo, 0) = 0")
            if user_col and user_col in cols:
                valid_ucol = require_valid_identifier(user_col, kind="column")
                where_clauses.append(valid_ucol + " = ?")
                params.append(user_id)

            query = build_select_sql(
                table_name,
                columns=(valid_ts,),
                where_sql=build_where_sql(where_clauses),
                table_allowlist=allowed_tables,
            )
            query = query.replace("SELECT " + valid_ts + " FROM", "SELECT " + valid_ts + " AS ts FROM", 1)
            for row in conn.execute(query, params).fetchall():
                day = _parse_iso_day(row["ts"], timezone_name=timezone_name)
                if day is not None:
                    events.append(
                        {
                            "day": day,
                            "bucket": bucket,
                            "source": table_name,
                            "label": label,
                        }
                    )
    finally:
        conn.close()

    return events


def record_daily_checkin(
    user_id: str,
    category: str = "dsa_coding",
    minutes_spent: Any = 30,
    note: str = "",
    checkin_date: Optional[str] = None,
    db_path: Optional[str] = None,
    timezone_name: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    clean_cat = (category or "dsa_coding").strip().lower()
    if clean_cat not in CHECKIN_CATEGORIES:
        raise StreakTrackerError(
            f"Unsupported check-in category '{category}'. "
            f"Choose from: {', '.join(CHECKIN_CATEGORIES.keys())}."
        )

    try:
        mins = int(minutes_spent)
    except (TypeError, ValueError) as exc:
        raise StreakTrackerError("Minutes spent must be a positive integer.") from exc

    if not (5 <= mins <= 720):
        raise StreakTrackerError("Minutes spent must be between 5 and 720 minutes.")

    instant_utc = now_utc or utc_now()
    if checkin_date:
        parsed_day = _parse_iso_day(checkin_date)
        if parsed_day is None:
            raise StreakTrackerError("Check-in date must be in YYYY-MM-DD format.")
        day_iso = parsed_day.isoformat()
        resolved_tz = timezone_name or get_user_timezone(user_id, db_path=db_path)
    else:
        local_day, resolved_tz = get_user_reference_date(
            user_id,
            now_utc=instant_utc,
            timezone_override=timezone_name,
            db_path=db_path,
        )
        day_iso = local_day.isoformat()

    clean_note = (note or "").strip()[:300]
    checkin_id = f"chk-{uuid.uuid4().hex[:12]}"
    now_iso = instant_utc.isoformat()

    conn = _get_rw_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO daily_prep_checkins (
                id, user_id, checkin_date, category, minutes_spent, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (checkin_id, user_id, day_iso, clean_cat, mins, clean_note, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "id": checkin_id,
        "checkin_date": day_iso,
        "category": clean_cat,
        "category_label": CHECKIN_CATEGORIES[clean_cat],
        "minutes_spent": mins,
        "note": clean_note,
    }


def save_weekly_goals(
    user_id: str,
    goals_payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, int]:
    if not isinstance(goals_payload, dict):
        raise StreakTrackerError("Invalid weekly goals payload.")

    validated: Dict[str, int] = {}
    for key, default_val in DEFAULT_WEEKLY_GOALS.items():
        raw = goals_payload.get(key, default_val)
        try:
            num = int(raw)
        except (TypeError, ValueError) as exc:
            raise StreakTrackerError(f"Weekly target for '{key}' must be an integer.") from exc
        if not (1 <= num <= 50):
            raise StreakTrackerError(f"Weekly target for '{key}' must be between 1 and 50.")
        validated[key] = num

    now_iso = utc_now().isoformat()
    conn = _get_rw_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO weekly_prep_goals (user_id, goals_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                goals_json = excluded.goals_json,
                updated_at = excluded.updated_at
            """,
            (user_id, json.dumps(validated), now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return validated


def _load_user_weekly_goals(
    user_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, int]:
    conn = _get_rw_connection(db_path)
    try:
        row = conn.execute(
            "SELECT goals_json FROM weekly_prep_goals WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            return dict(DEFAULT_WEEKLY_GOALS)
        parsed = json.loads(row["goals_json"])
        merged = dict(DEFAULT_WEEKLY_GOALS)
        for k in DEFAULT_WEEKLY_GOALS:
            if k in parsed:
                merged[k] = int(parsed[k])
        return merged
    finally:
        conn.close()


def compute_streaks(active_days: List[date], reference_date: Optional[date] = None) -> Tuple[int, int]:
    """
    Computes `(current_streak, longest_streak)` from a collection of active dates.
    Current streak remains active if the student practiced today or yesterday.
    """
    if not active_days:
        return 0, 0

    unique_days = sorted(set(active_days))
    longest = 1
    run = 1
    for i in range(1, len(unique_days)):
        if (unique_days[i] - unique_days[i - 1]).days == 1:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 1

    today = reference_date or datetime.now(timezone.utc).date()
    day_set = set(unique_days)

    if today in day_set:
        cursor = today
    elif (today - timedelta(days=1)) in day_set:
        cursor = today - timedelta(days=1)
    else:
        return 0, longest

    current = 0
    while cursor in day_set:
        current += 1
        cursor -= timedelta(days=1)

    return current, longest


def build_streak_and_weekly_digest(
    user_id: str,
    weeks: int = 12,
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
    timezone_name: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Aggregates dedicated daily check-ins plus read-only timestamps from existing
    SQLite tables to produce:
      - Current streak & longest streak
      - 12-week (84-day) visual activity heatmap cells (intensity levels 0–4)
      - Current week (Monday–Sunday) goal completion bars
      - Recent check-in log
    """
    resolved_day, resolved_tz = get_user_reference_date(
        user_id,
        now_utc=now_utc,
        timezone_override=timezone_name,
        db_path=db_path,
    )
    today = reference_date or resolved_day
    total_days = max(7, min(26, int(weeks)) * 7)

    # Ensure dedicated tables exist, then query user check-ins
    rw_conn = _get_rw_connection(db_path)
    try:
        checkin_rows = rw_conn.execute(
            """
            SELECT id, checkin_date, category, minutes_spent, note
            FROM daily_prep_checkins
            WHERE user_id = ?
            ORDER BY checkin_date DESC, created_at DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        rw_conn.close()

    weekly_goals = _load_user_weekly_goals(user_id=user_id, db_path=db_path)

    # Combine dedicated check-ins + read-only events from existing SQLite tables
    daily_counts: Dict[date, int] = defaultdict(int)
    daily_minutes: Dict[date, int] = defaultdict(int)
    all_active_days: List[date] = []

    # Current week window (Monday -> Sunday)
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)

    weekly_actuals: Dict[str, int] = {
        "analyses": 0,
        "practice_sessions": 0,
        "dsa_reviews": 0,
        "daily_checkins": 0,
    }
    weekly_checkin_days: set[date] = set()

    recent_checkins: List[Dict[str, Any]] = []
    for row in checkin_rows:
        c_day = _parse_iso_day(row["checkin_date"])
        if c_day is None:
            continue
        daily_counts[c_day] += 1
        daily_minutes[c_day] += int(row["minutes_spent"] or 0)
        all_active_days.append(c_day)

        if week_start <= c_day <= week_end:
            weekly_checkin_days.add(c_day)
            cat = row["category"]
            if cat in ("dsa_coding", "core_cs"):
                weekly_actuals["dsa_reviews"] += 1
            elif cat in ("mock_interview", "group_discussion"):
                weekly_actuals["practice_sessions"] += 1
            elif cat == "resume_applications":
                weekly_actuals["analyses"] += 1

        if len(recent_checkins) < 10:
            recent_checkins.append(
                {
                    "id": row["id"],
                    "checkin_date": row["checkin_date"],
                    "category": row["category"],
                    "category_label": CHECKIN_CATEGORIES.get(row["category"], row["category"]),
                    "minutes_spent": int(row["minutes_spent"] or 0),
                    "note": row["note"] or "",
                }
            )

    weekly_actuals["daily_checkins"] = len(weekly_checkin_days)

    readonly_events = _read_existing_activity_events(
        user_id=user_id,
        db_path=db_path,
        timezone_name=resolved_tz,
    )
    for ev in readonly_events:
        ev_day: date = ev["day"]
        daily_counts[ev_day] += 1
        all_active_days.append(ev_day)
        if week_start <= ev_day <= week_end:
            bucket = ev["bucket"]
            if bucket in weekly_actuals:
                weekly_actuals[bucket] += 1

    current_streak, longest_streak = compute_streaks(all_active_days, reference_date=today)

    # Build 84-day heatmap grid ending on `today`
    start_grid_day = today - timedelta(days=total_days - 1)
    heatmap_days: List[Dict[str, Any]] = []
    for offset in range(total_days):
        cursor_day = start_grid_day + timedelta(days=offset)
        count = daily_counts.get(cursor_day, 0)
        mins = daily_minutes.get(cursor_day, 0)
        if count == 0:
            level = 0
        elif count == 1:
            level = 1
        elif count == 2:
            level = 2
        elif count <= 4:
            level = 3
        else:
            level = 4

        heatmap_days.append(
            {
                "date": cursor_day.isoformat(),
                "weekday": cursor_day.strftime("%a"),
                "count": count,
                "minutes": mins,
                "level": level,
            }
        )

    goal_labels = {
        "daily_checkins": "Daily Prep Check-Ins (Days)",
        "analyses": "Resume Analyses & Applications",
        "practice_sessions": "Mock Interviews & GD Sessions",
        "dsa_reviews": "DSA & Core CS Revision Sessions",
    }

    weekly_progress_bars: List[Dict[str, Any]] = []
    for key, label in goal_labels.items():
        target = max(1, int(weekly_goals.get(key, DEFAULT_WEEKLY_GOALS[key])))
        completed = int(weekly_actuals.get(key, 0))
        pct = round(min(100.0, (completed / target) * 100.0), 1)
        weekly_progress_bars.append(
            {
                "key": key,
                "label": label,
                "completed": completed,
                "target": target,
                "completion_pct": pct,
                "is_met": completed >= target,
            }
        )

    overall_weekly_pct = round(
        sum(b["completion_pct"] for b in weekly_progress_bars) / len(weekly_progress_bars),
        1,
    )

    return {
        "as_of_date": today.isoformat(),
        "timezone": resolved_tz,
        "week_window": {
            "start": week_start.isoformat(),
            "end": week_end.isoformat(),
        },
        "streaks": {
            "current_streak_days": current_streak,
            "longest_streak_days": longest_streak,
            "total_active_days": len(set(all_active_days)),
            "readonly_events_aggregated": len(readonly_events),
        },
        "weekly_goals": weekly_goals,
        "weekly_progress_bars": weekly_progress_bars,
        "overall_weekly_completion_pct": overall_weekly_pct,
        "heatmap_days": heatmap_days,
        "recent_checkins": recent_checkins,
        "checkin_categories": CHECKIN_CATEGORIES,
    }


def render_weekly_digest_markdown(digest: Dict[str, Any]) -> str:
    """
    Renders a clean GitHub Flavored Markdown weekly placement readiness summary
    suitable for Notion, Obsidian, or GitHub study logs.
    """
    streaks = digest["streaks"]
    window = digest["week_window"]
    lines: List[str] = [
        "# Weekly Campus Placement Readiness Digest",
        "",
        f"- **Reporting Week:** {window['start']} to {window['end']}",
        f"- **Current Streak:** {streaks['current_streak_days']} day(s)",
        f"- **Longest Streak:** {streaks['longest_streak_days']} day(s)",
        f"- **Total Active Prep Days:** {streaks['total_active_days']} day(s)",
        f"- **Overall Weekly Goal Completion:** {digest['overall_weekly_completion_pct']:.1f}%",
        "",
        "## Weekly Target Completion",
        "",
        "| Goal Area | Completed | Target | Completion | Status |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]

    for bar in digest["weekly_progress_bars"]:
        status_txt = "Achieved" if bar["is_met"] else "In Progress"
        lines.append(
            f"| {bar['label']} | {bar['completed']} | {bar['target']} | {bar['completion_pct']:.1f}% | {status_txt} |"
        )

    lines.extend(["", "## Recent Daily Check-Ins", ""])
    if digest["recent_checkins"]:
        for item in digest["recent_checkins"]:
            note_suffix = f" — _{item['note']}_" if item["note"] else ""
            lines.append(
                f"- **{item['checkin_date']}**: {item['category_label']} ({item['minutes_spent']} mins){note_suffix}"
            )
    else:
        lines.append("- No manual daily check-ins logged yet.")

    lines.append("")
    return "\n".join(lines)
