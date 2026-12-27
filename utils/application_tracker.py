import json
import os
import sqlite3
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from config import Config
from db.connection import open_sqlite_connection

APPLICATION_STATUSES: Dict[str, str] = {
    "saved": "Saved",
    "applied": "Applied",
    "online_assessment": "Online Assessment",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Rejected",
}

TERMINAL_STATUSES = frozenset({"offer", "rejected"})
URGENT_DEADLINE_DAYS = 3

SORTABLE_FIELDS = frozenset({"company", "role", "status", "deadline", "updated_at"})


class ApplicationTrackerError(Exception):
    """Raised when application tracker input or JSON import validation fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS placement_applications (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            link TEXT,
            deadline TEXT,
            status TEXT NOT NULL DEFAULT 'saved',
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_placement_apps_user ON placement_applications(user_id)"
    )
    existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(placement_applications)").fetchall()}
    from utils.sql_safety import build_alter_add_column_sql

    for col_name, col_def in (
        ("archived_at", "TEXT"),
        ("archived_season", "TEXT"),
        ("rollover_id", "TEXT"),
    ):
        if col_name not in existing_cols:
            conn.execute(
                build_alter_add_column_sql(
                    "placement_applications",
                    col_name,
                    col_def,
                    table_allowlist={"placement_applications"},
                    column_allowlist={"archived_at", "archived_season", "rollover_id"},
                )
            )
    return conn


def _validate_url(raw_link: str) -> str:
    cleaned = (raw_link or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApplicationTrackerError(
            "Application link must be a valid HTTP or HTTPS URL (e.g., https://careers.company.com/job)."
        )
    return cleaned


def _validate_deadline(raw_deadline: str) -> str:
    cleaned = (raw_deadline or "").strip()
    if not cleaned:
        return ""
    try:
        parsed_date = date.fromisoformat(cleaned[:10])
    except ValueError as exc:
        raise ApplicationTrackerError(
            "Deadline must be a valid ISO date in YYYY-MM-DD format."
        ) from exc
    return parsed_date.isoformat()


def _validate_status(raw_status: str) -> str:
    normalized = (raw_status or "saved").strip().lower().replace(" ", "_")
    if normalized not in APPLICATION_STATUSES:
        raise ApplicationTrackerError(
            f"Invalid status '{raw_status}'. Supported statuses: {', '.join(APPLICATION_STATUSES.keys())}."
        )
    return normalized


def compute_deadline_metadata(
    deadline_iso: str,
    status: str,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Computes days remaining and whether the deadline falls within the next 3 days
    (`0 <= days_remaining <= 3`) for active (non-offer, non-rejected) applications.
    """
    if not deadline_iso:
        return {
            "days_remaining": None,
            "is_due_within_3_days": False,
            "is_overdue": False,
            "urgency_label": "",
        }

    today = reference_date or datetime.now(timezone.utc).date()
    try:
        due_date = date.fromisoformat(deadline_iso[:10])
    except ValueError:
        return {
            "days_remaining": None,
            "is_due_within_3_days": False,
            "is_overdue": False,
            "urgency_label": "",
        }

    delta_days = (due_date - today).days
    is_active = status not in TERMINAL_STATUSES

    if not is_active:
        return {
            "days_remaining": delta_days,
            "is_due_within_3_days": False,
            "is_overdue": False,
            "urgency_label": "",
        }

    if delta_days < 0:
        return {
            "days_remaining": delta_days,
            "is_due_within_3_days": False,
            "is_overdue": True,
            "urgency_label": f"Overdue by {abs(delta_days)}d",
        }

    if 0 <= delta_days <= URGENT_DEADLINE_DAYS:
        label = "Due today" if delta_days == 0 else f"Due in {delta_days}d"
        return {
            "days_remaining": delta_days,
            "is_due_within_3_days": True,
            "is_overdue": False,
            "urgency_label": label,
        }

    return {
        "days_remaining": delta_days,
        "is_due_within_3_days": False,
        "is_overdue": False,
        "urgency_label": f"In {delta_days}d",
    }


def _enrich_row(row: sqlite3.Row, reference_date: Optional[date] = None) -> Dict[str, Any]:
    item = dict(row)
    item["status_label"] = APPLICATION_STATUSES.get(item["status"], item["status"].title())
    item.update(
        compute_deadline_metadata(
            deadline_iso=item.get("deadline") or "",
            status=item.get("status") or "saved",
            reference_date=reference_date,
        )
    )
    return item


def create_application(
    user_id: str,
    data: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    company = (data.get("company") or "").strip()
    role = (data.get("role") or "").strip()
    if not company:
        raise ApplicationTrackerError("Company name is required.")
    if not role:
        raise ApplicationTrackerError("Role title is required.")

    link = _validate_url(data.get("link") or "")
    deadline = _validate_deadline(data.get("deadline") or "")
    status = _validate_status(data.get("status") or "saved")
    notes = (data.get("notes") or "").strip()[:2000]

    app_id = f"app-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = _get_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO placement_applications (
                id, user_id, company, role, link, deadline, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                app_id,
                user_id,
                company[:160],
                role[:160],
                link,
                deadline,
                status,
                notes,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM placement_applications WHERE id = ? AND user_id = ?",
            (app_id, user_id),
        ).fetchone()
        return _enrich_row(row)
    finally:
        conn.close()


def list_applications(
    user_id: str,
    status_filter: str = "all",
    sort_by: str = "deadline",
    sort_dir: str = "asc",
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
    include_archived: bool = False,
) -> List[Dict[str, Any]]:
    clean_filter = (status_filter or "all").strip().lower()
    if clean_filter != "all" and clean_filter not in APPLICATION_STATUSES:
        raise ApplicationTrackerError(f"Unsupported status filter '{status_filter}'.")

    clean_sort = (sort_by or "deadline").strip().lower()
    if clean_sort not in SORTABLE_FIELDS:
        clean_sort = "deadline"

    reverse = (sort_dir or "asc").strip().lower() == "desc"

    conn = _get_conn(db_path)
    try:
        archive_clause = "" if include_archived else " AND archived_at IS NULL"
        if clean_filter == "all":
            rows = conn.execute(
                "SELECT * FROM placement_applications WHERE user_id = ?" + archive_clause,
                (user_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM placement_applications WHERE user_id = ? AND status = ?" + archive_clause,
                (user_id, clean_filter),
            ).fetchall()

        items = [_enrich_row(r, reference_date=reference_date) for r in rows]

        def sort_key(entry: Dict[str, Any]) -> Tuple[int, str]:
            val = (entry.get(clean_sort) or "").lower()
            # Push empty deadlines to the end regardless of ascending/descending order
            if clean_sort == "deadline" and not val:
                return (1, "")
            return (0, val)

        items.sort(key=sort_key, reverse=reverse)
        if clean_sort == "deadline" and reverse:
            # Keep empty deadlines at the bottom even in descending sort
            with_dates = [x for x in items if x.get("deadline")]
            without_dates = [x for x in items if not x.get("deadline")]
            items = with_dates + without_dates

        return items
    finally:
        conn.close()


def update_application(
    user_id: str,
    app_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = _get_conn(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM placement_applications WHERE id = ? AND user_id = ?",
            (app_id, user_id),
        ).fetchone()
        if not existing:
            raise ApplicationTrackerError("Application entry not found.", status_code=404)

        company = (
            (updates["company"] or "").strip()
            if "company" in updates
            else existing["company"]
        )
        role = (
            (updates["role"] or "").strip()
            if "role" in updates
            else existing["role"]
        )
        if not company or not role:
            raise ApplicationTrackerError("Company and role cannot be empty.")

        link = (
            _validate_url(updates.get("link") or "")
            if "link" in updates
            else (existing["link"] or "")
        )
        deadline = (
            _validate_deadline(updates.get("deadline") or "")
            if "deadline" in updates
            else (existing["deadline"] or "")
        )
        status = (
            _validate_status(updates.get("status") or "saved")
            if "status" in updates
            else existing["status"]
        )
        notes = (
            (updates.get("notes") or "").strip()[:2000]
            if "notes" in updates
            else (existing["notes"] or "")
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE placement_applications
            SET company = ?, role = ?, link = ?, deadline = ?, status = ?, notes = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                company[:160],
                role[:160],
                link,
                deadline,
                status,
                notes,
                now_iso,
                app_id,
                user_id,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM placement_applications WHERE id = ? AND user_id = ?",
            (app_id, user_id),
        ).fetchone()
        return _enrich_row(updated)
    finally:
        conn.close()


def delete_application(
    user_id: str,
    app_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = _get_conn(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM placement_applications WHERE id = ? AND user_id = ?",
            (app_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def export_applications_json(
    user_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    items = list_applications(user_id=user_id, status_filter="all", db_path=db_path)
    clean_records = [
        {
            "id": item["id"],
            "company": item["company"],
            "role": item["role"],
            "link": item.get("link") or "",
            "deadline": item.get("deadline") or "",
            "status": item["status"],
            "notes": item.get("notes") or "",
            "created_at": item["created_at"],
            "updated_at": item["updated_at"],
        }
        for item in items
    ]
    return {
        "schema": "campus-placement-applications-v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "count": len(clean_records),
        "applications": clean_records,
    }


def import_applications_json(
    user_id: str,
    raw_payload: Any,
    replace_existing: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Imports applications from either:
      - an export envelope `{"applications": [...]}`
      - a top-level JSON list `[...]`
    Validates every record before committing to SQLite.
    """
    if isinstance(raw_payload, str):
        try:
            parsed = json.loads(raw_payload)
        except json.JSONDecodeError as exc:
            raise ApplicationTrackerError("Invalid JSON file format.") from exc
    else:
        parsed = raw_payload

    if isinstance(parsed, dict) and isinstance(parsed.get("applications"), list):
        records = parsed["applications"]
    elif isinstance(parsed, list):
        records = parsed
    else:
        raise ApplicationTrackerError(
            "JSON must be an array of applications or an object containing an 'applications' list."
        )

    validated_rows: List[Dict[str, str]] = []
    for idx, entry in enumerate(records, start=1):
        if not isinstance(entry, dict):
            raise ApplicationTrackerError(f"Item #{idx} in JSON must be an object.")
        company = (entry.get("company") or "").strip()
        role = (entry.get("role") or "").strip()
        if not company or not role:
            raise ApplicationTrackerError(
                f"Item #{idx} is missing required 'company' or 'role' fields."
            )
        validated_rows.append(
            {
                "company": company[:160],
                "role": role[:160],
                "link": _validate_url(entry.get("link") or ""),
                "deadline": _validate_deadline(entry.get("deadline") or ""),
                "status": _validate_status(entry.get("status") or "saved"),
                "notes": (entry.get("notes") or "").strip()[:2000],
            }
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn(db_path)
    try:
        if replace_existing:
            conn.execute(
                "DELETE FROM placement_applications WHERE user_id = ?",
                (user_id,),
            )

        for row in validated_rows:
            app_id = f"app-{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO placement_applications (
                    id, user_id, company, role, link, deadline, status, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    app_id,
                    user_id,
                    row["company"],
                    row["role"],
                    row["link"],
                    row["deadline"],
                    row["status"],
                    row["notes"],
                    now_iso,
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()

    return {
        "imported_count": len(validated_rows),
        "replaced_existing": replace_existing,
    }
