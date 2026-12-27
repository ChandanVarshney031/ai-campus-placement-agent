import json
import os
import sqlite3
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

REFERRAL_STATUSES: Dict[str, str] = {
    "drafted": "Drafted",
    "sent": "Sent",
    "follow_up_due": "Follow-Up Due",
    "referred": "Referred",
    "no_response": "No Response",
}

FOLLOW_UP_THRESHOLD_DAYS = 5
ACTIVE_FOLLOW_UP_STATUSES = frozenset({"sent", "follow_up_due"})


class ReferralStoreError(Exception):
    """Raised when referral CRM validation or JSON import fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_referral_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS referral_outreach (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            referrer_name TEXT NOT NULL,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            job_id TEXT NOT NULL DEFAULT '',
            outreach_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'drafted',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_referral_outreach_user ON referral_outreach(user_id)"
    )
    return conn


def _validate_status(raw_status: str) -> str:
    normalized = (
        (raw_status or "drafted")
        .strip()
        .lower()
        .replace("-", "_")
        .replace(" ", "_")
    )
    if normalized not in REFERRAL_STATUSES:
        raise ReferralStoreError(
            f"Invalid referral status '{raw_status}'. "
            f"Supported statuses: {', '.join(REFERRAL_STATUSES.keys())}."
        )
    return normalized


def _validate_iso_date(raw_date: str) -> str:
    cleaned = (raw_date or "").strip()
    if not cleaned:
        return ""
    try:
        return date.fromisoformat(cleaned[:10]).isoformat()
    except ValueError as exc:
        raise ReferralStoreError("Outreach date must be in YYYY-MM-DD format.") from exc


def compute_follow_up_alert(
    outreach_date_iso: str,
    status: str,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Computes whether an automatic 5-day follow-up alert applies:
      - Triggers when `status` is `sent` or `follow_up_due` AND
        `(reference_date - outreach_date).days >= 5`.
      - Suppressed for `drafted`, `referred`, or `no_response`.
    """
    if status == "follow_up_due" and not outreach_date_iso:
        return {
            "days_since_outreach": None,
            "is_follow_up_due": True,
            "effective_status": "follow_up_due",
            "effective_status_label": REFERRAL_STATUSES["follow_up_due"],
            "alert_message": "Follow-Up Due",
        }

    if not outreach_date_iso:
        return {
            "days_since_outreach": None,
            "is_follow_up_due": False,
            "effective_status": status,
            "effective_status_label": REFERRAL_STATUSES.get(status, status.title()),
            "alert_message": "",
        }

    today = reference_date or datetime.now(timezone.utc).date()
    try:
        sent_date = date.fromisoformat(outreach_date_iso[:10])
    except ValueError:
        return {
            "days_since_outreach": None,
            "is_follow_up_due": False,
            "effective_status": status,
            "effective_status_label": REFERRAL_STATUSES.get(status, status.title()),
            "alert_message": "",
        }

    elapsed_days = (today - sent_date).days
    is_due = (status in ACTIVE_FOLLOW_UP_STATUSES) and (elapsed_days >= FOLLOW_UP_THRESHOLD_DAYS)

    effective_status = "follow_up_due" if is_due else status
    alert_msg = (
        f"Follow-up due ({elapsed_days}d since outreach)"
        if is_due
        else (f"{elapsed_days}d ago" if elapsed_days >= 0 else f"Scheduled in {abs(elapsed_days)}d")
    )

    return {
        "days_since_outreach": elapsed_days,
        "is_follow_up_due": is_due,
        "effective_status": effective_status,
        "effective_status_label": REFERRAL_STATUSES.get(effective_status, effective_status.title()),
        "alert_message": alert_msg,
    }


def _enrich_referral_row(
    row: sqlite3.Row,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    item = dict(row)
    item["status_label"] = REFERRAL_STATUSES.get(item["status"], item["status"].title())
    item.update(
        compute_follow_up_alert(
            outreach_date_iso=item.get("outreach_date") or "",
            status=item.get("status") or "drafted",
            reference_date=reference_date,
        )
    )
    return item


def create_referral_record(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ReferralStoreError("Invalid referral payload.")

    referrer_name = (payload.get("referrer_name") or "").strip()
    company = (payload.get("company") or "").strip()
    role = (payload.get("role") or "").strip()

    if not referrer_name:
        raise ReferralStoreError("Referrer name is required.")
    if not company:
        raise ReferralStoreError("Company name is required.")
    if not role:
        raise ReferralStoreError("Target role is required.")

    job_id = (payload.get("job_id") or "").strip()[:80]
    status = _validate_status(payload.get("status") or "drafted")
    raw_date = (payload.get("outreach_date") or "").strip()

    # Auto-populate today's UTC date when marked 'sent' without an explicit date
    if status == "sent" and not raw_date:
        outreach_date = datetime.now(timezone.utc).date().isoformat()
    else:
        outreach_date = _validate_iso_date(raw_date)

    notes = (payload.get("notes") or "").strip()[:2000]
    ref_id = f"ref-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_referral_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO referral_outreach (
                id, user_id, referrer_name, company, role, job_id, outreach_date, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ref_id,
                user_id,
                referrer_name[:120],
                company[:120],
                role[:120],
                job_id,
                outreach_date,
                status,
                notes,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM referral_outreach WHERE id = ? AND user_id = ?",
            (ref_id, user_id),
        ).fetchone()
        return _enrich_referral_row(row)
    finally:
        conn.close()


def list_referral_records(
    user_id: str,
    status_filter: str = "all",
    search_query: str = "",
    only_follow_up_due: bool = False,
    reference_date: Optional[date] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clean_filter = (status_filter or "all").strip().lower().replace("-", "_").replace(" ", "_")
    if clean_filter != "all" and clean_filter not in REFERRAL_STATUSES:
        raise ReferralStoreError(f"Unsupported status filter '{status_filter}'.")

    conn = get_referral_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM referral_outreach WHERE user_id = ? ORDER BY updated_at DESC",
            (user_id,),
        ).fetchall()
        items = [_enrich_referral_row(r, reference_date=reference_date) for r in rows]
    finally:
        conn.close()

    if clean_filter != "all":
        items = [
            item
            for item in items
            if item["status"] == clean_filter or item["effective_status"] == clean_filter
        ]

    if only_follow_up_due:
        items = [item for item in items if item["is_follow_up_due"]]

    q = (search_query or "").strip().lower()
    if q:
        items = [
            item
            for item in items
            if q in item["referrer_name"].lower()
            or q in item["company"].lower()
            or q in item["role"].lower()
            or q in (item.get("job_id") or "").lower()
        ]

    return items


def update_referral_record(
    user_id: str,
    referral_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_referral_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM referral_outreach WHERE id = ? AND user_id = ?",
            (referral_id, user_id),
        ).fetchone()
        if not existing:
            raise ReferralStoreError("Referral outreach record not found.", status_code=404)

        referrer_name = (
            (updates["referrer_name"] or "").strip()
            if "referrer_name" in updates
            else existing["referrer_name"]
        )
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
        if not (referrer_name and company and role):
            raise ReferralStoreError("Referrer name, company, and role cannot be empty.")

        job_id = (
            (updates.get("job_id") or "").strip()[:80]
            if "job_id" in updates
            else (existing["job_id"] or "")
        )
        status = (
            _validate_status(updates.get("status") or "drafted")
            if "status" in updates
            else existing["status"]
        )
        raw_date = (
            (updates.get("outreach_date") or "").strip()
            if "outreach_date" in updates
            else (existing["outreach_date"] or "")
        )
        if status == "sent" and not raw_date:
            outreach_date = datetime.now(timezone.utc).date().isoformat()
        else:
            outreach_date = _validate_iso_date(raw_date)

        notes = (
            (updates.get("notes") or "").strip()[:2000]
            if "notes" in updates
            else (existing["notes"] or "")
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE referral_outreach
            SET referrer_name = ?, company = ?, role = ?, job_id = ?, outreach_date = ?,
                status = ?, notes = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                referrer_name[:120],
                company[:120],
                role[:120],
                job_id,
                outreach_date,
                status,
                notes,
                now_iso,
                referral_id,
                user_id,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM referral_outreach WHERE id = ? AND user_id = ?",
            (referral_id, user_id),
        ).fetchone()
        return _enrich_referral_row(updated)
    finally:
        conn.close()


def delete_referral_record(
    user_id: str,
    referral_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_referral_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM referral_outreach WHERE id = ? AND user_id = ?",
            (referral_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def export_referrals_json(
    user_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    records = list_referral_records(user_id=user_id, db_path=db_path)
    clean_entries = [
        {
            "referrer_name": r["referrer_name"],
            "company": r["company"],
            "role": r["role"],
            "job_id": r.get("job_id") or "",
            "outreach_date": r.get("outreach_date") or "",
            "status": r["status"],
            "notes": r.get("notes") or "",
        }
        for r in records
    ]
    return {
        "schema": "campus-referral-crm-v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "count": len(clean_entries),
        "referrals": clean_entries,
    }


def import_referrals_json(
    user_id: str,
    raw_payload: Any,
    replace_existing: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    if isinstance(raw_payload, str):
        try:
            parsed = json.loads(raw_payload)
        except json.JSONDecodeError as exc:
            raise ReferralStoreError("Invalid JSON file format.") from exc
    else:
        parsed = raw_payload

    if isinstance(parsed, dict) and isinstance(parsed.get("referrals"), list):
        entries = parsed["referrals"]
    elif isinstance(parsed, list):
        entries = parsed
    else:
        raise ReferralStoreError(
            "JSON must be a list of referral records or an object containing a 'referrals' array."
        )

    validated: List[Dict[str, str]] = []
    for idx, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ReferralStoreError(f"Referral entry #{idx} must be a JSON object.")
        referrer_name = (entry.get("referrer_name") or "").strip()
        company = (entry.get("company") or "").strip()
        role = (entry.get("role") or "").strip()
        if not (referrer_name and company and role):
            raise ReferralStoreError(
                f"Referral entry #{idx} is missing required 'referrer_name', 'company', or 'role'."
            )
        validated.append(
            {
                "referrer_name": referrer_name[:120],
                "company": company[:120],
                "role": role[:120],
                "job_id": (entry.get("job_id") or "").strip()[:80],
                "outreach_date": _validate_iso_date(entry.get("outreach_date") or ""),
                "status": _validate_status(entry.get("status") or "drafted"),
                "notes": (entry.get("notes") or "").strip()[:2000],
            }
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_referral_db_connection(db_path)
    try:
        if replace_existing:
            conn.execute("DELETE FROM referral_outreach WHERE user_id = ?", (user_id,))

        for row in validated:
            conn.execute(
                """
                INSERT INTO referral_outreach (
                    id, user_id, referrer_name, company, role, job_id, outreach_date, status, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"ref-{uuid.uuid4().hex[:12]}",
                    user_id,
                    row["referrer_name"],
                    row["company"],
                    row["role"],
                    row["job_id"],
                    row["outreach_date"],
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
        "imported_count": len(validated),
        "replaced_existing": replace_existing,
    }
