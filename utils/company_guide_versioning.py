"""
Company Guide Versioning, Two-Admin Review & Rollback Service (#2723).

Provides immutable version history, optional two-admin review gating before edits
go live to students, rollback to any prior approved snapshot, and audit logging.

Key guarantees:
1. Every create, edit, or rollback creates a version entry in `company_guide_versions`
   recording `author_id`, `reason`, `snapshot_json`, `diff_summary_json`, and `status`.
2. When review is enabled (`COMPANY_GUIDE_REVIEW_REQUIRED` or `require_review=True`),
   changes are persisted as `pending` without modifying live student-facing data in
   `company_profiles`.
3. Approving a pending change requires a second admin (`reviewer_id != author_id`
   when `enforce_two_admin=True`) before the snapshot is published live.
4. Rolling back restores a previous version's snapshot to `company_profiles`, appends
   a new `'rollback'` version record, and logs the action in `company_guide_audit_logs`.
5. Student queries only return `approval_status = 'approved'` records.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import config
from db.connection import get_db_connection

logger = logging.getLogger(__name__)

COMPANY_GUIDE_REVIEW_FLAG = "company_guide_review"

VERSIONABLE_FIELDS = (
    "company_name",
    "industry",
    "website_url",
    "careers_url",
    "logo_url",
    "overview",
    "hiring_tier",
    "hiring_workflow",
    "primary_tech_stack",
    "typical_ctc_range",
    "headquarters",
    "eligibility",
    "notes",
    "drive_date",
    "is_active",
    "source_name",
    "source_url",
    "verification_status",
    "last_updated",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_bool_env(raw: Optional[str]) -> Optional[bool]:
    if raw is None or not str(raw).strip():
        return None
    val = str(raw).strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    return None


def is_company_guide_review_enabled() -> bool:
    """Returns True when company guide changes require second-admin approval before going live."""
    env_flag = _parse_bool_env(os.getenv("COMPANY_GUIDE_REVIEW_REQUIRED"))
    if env_flag is not None:
        return env_flag

    cfg_val = getattr(config, "COMPANY_GUIDE_REVIEW_REQUIRED", None)
    if isinstance(cfg_val, bool):
        return cfg_val

    try:
        from utils.feature_flags import feature_flags
        return bool(feature_flags.is_enabled(COMPANY_GUIDE_REVIEW_FLAG, default=False))
    except Exception:
        pass

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='company_guide_settings'"
            )
            if cursor.fetchone():
                cursor.execute(
                    "SELECT value FROM company_guide_settings WHERE key = ?",
                    (COMPANY_GUIDE_REVIEW_FLAG,),
                )
                row = cursor.fetchone()
                if row:
                    val = row["value"] if isinstance(row, (sqlite3.Row, dict)) else row[0]
                    return str(val).strip().lower() in {"1", "true", "yes", "on"}
    except Exception:
        pass
    return False


def set_company_guide_review_required(enabled: bool, admin_id: str = "admin") -> bool:
    """Persists the runtime two-admin review setting via feature_flags or local settings table."""
    val_bool = bool(enabled)
    try:
        from utils.feature_flags import feature_flags

        feature_flags.set_flag(
            COMPANY_GUIDE_REVIEW_FLAG,
            val_bool,
            description="Require second-admin review before company guide edits go live (#2723)",
            admin_id=admin_id or "admin",
        )
        return val_bool
    except Exception:
        with get_db_connection() as conn:
            ensure_company_guide_versioning_tables(conn)
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO company_guide_settings (key, value, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    COMPANY_GUIDE_REVIEW_FLAG,
                    "true" if val_bool else "false",
                    admin_id or "admin",
                    _utc_now_iso(),
                ),
            )
            conn.commit()
        return val_bool


def ensure_company_guide_versioning_tables(conn: sqlite3.Connection) -> None:
    """Creates version history and audit log tables and ensures migration columns exist."""
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_guide_versions (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            version_number INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            diff_summary_json TEXT DEFAULT '[]',
            change_type TEXT NOT NULL DEFAULT 'update',
            author_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'approved',
            reviewer_id TEXT,
            review_notes TEXT,
            reviewed_at TEXT,
            rolled_back_from_version INTEGER,
            created_at TEXT NOT NULL
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_cgv_company_ver "
        "ON company_guide_versions(company_id, version_number DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_cgv_status "
        "ON company_guide_versions(status, created_at DESC)"
    )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_guide_audit_logs (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            action TEXT NOT NULL,
            version_number INTEGER,
            actor_id TEXT NOT NULL,
            reason TEXT,
            details_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_cgal_company_time "
        "ON company_guide_audit_logs(company_id, created_at DESC)"
    )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_guide_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_by TEXT,
            updated_at TEXT NOT NULL
        )
    """)

    # Ensure approval_status & current_version exist on company_profiles if table already created
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='company_profiles'")
    if cursor.fetchone():
        cursor.execute("PRAGMA table_info(company_profiles)")
        cols = {row["name"] if isinstance(row, (sqlite3.Row, dict)) else row[1] for row in cursor.fetchall()}
        if "approval_status" not in cols:
            cursor.execute("ALTER TABLE company_profiles ADD COLUMN approval_status TEXT DEFAULT 'approved'")
        if "current_version" not in cols:
            cursor.execute("ALTER TABLE company_profiles ADD COLUMN current_version INTEGER DEFAULT 1")

    conn.commit()


def extract_company_snapshot(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Extracts canonical versionable fields from a company profile dict."""
    snapshot: Dict[str, Any] = {}
    for field in VERSIONABLE_FIELDS:
        if field == "hiring_workflow":
            val = profile.get("hiring_workflow")
            if val is None and "hiring_workflow_json" in profile:
                try:
                    val = json.loads(profile.get("hiring_workflow_json") or "[]")
                except Exception:
                    val = []
            snapshot[field] = list(val) if isinstance(val, list) else []
        elif field == "primary_tech_stack":
            val = profile.get("primary_tech_stack")
            if val is None and "primary_tech_stack_json" in profile:
                try:
                    val = json.loads(profile.get("primary_tech_stack_json") or "[]")
                except Exception:
                    val = []
            snapshot[field] = list(val) if isinstance(val, list) else []
        elif field == "is_active":
            raw_active = profile.get("is_active", True)
            snapshot[field] = bool(raw_active)
        else:
            snapshot[field] = profile.get(field)
    return snapshot


def compute_snapshot_diff(
    old_snapshot: Optional[Dict[str, Any]],
    new_snapshot: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Computes field-level changes between two company snapshots."""
    before = old_snapshot or {}
    diffs: List[Dict[str, Any]] = []
    for field in VERSIONABLE_FIELDS:
        old_val = before.get(field)
        new_val = new_snapshot.get(field)
        if old_val != new_val:
            diffs.append({"field": field, "old": old_val, "new": new_val})
    return diffs


def _format_version_row(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    try:
        d["snapshot"] = json.loads(d.get("snapshot_json") or "{}")
    except Exception:
        d["snapshot"] = {}
    try:
        d["diff_summary"] = json.loads(d.get("diff_summary_json") or "[]")
    except Exception:
        d["diff_summary"] = []
    return d


def _format_audit_row(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    try:
        d["details"] = json.loads(d.get("details_json") or "{}")
    except Exception:
        d["details"] = {}
    return d


def record_company_guide_audit_log(
    conn: sqlite3.Connection,
    company_id: str,
    company_name: str,
    action: str,
    actor_id: str,
    version_number: Optional[int] = None,
    reason: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> str:
    """Appends an immutable entry to `company_guide_audit_logs`."""
    log_id = str(uuid.uuid4())
    now_iso = _utc_now_iso()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO company_guide_audit_logs (
            id, company_id, company_name, action, version_number,
            actor_id, reason, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        log_id,
        company_id,
        company_name,
        action,
        version_number,
        str(actor_id or "system"),
        (reason or "").strip() or None,
        json.dumps(details or {}),
        now_iso,
    ))
    return log_id


def _next_version_number(conn: sqlite3.Connection, company_id: str) -> int:
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COALESCE(MAX(version_number), 0) FROM company_guide_versions WHERE company_id = ?",
        (company_id,),
    )
    row = cursor.fetchone()
    return int(row[0] or 0) + 1


def record_company_guide_version(
    conn: sqlite3.Connection,
    company_id: str,
    company_name: str,
    snapshot: Dict[str, Any],
    author_id: str,
    reason: str,
    change_type: str = "update",
    status: str = "approved",
    previous_snapshot: Optional[Dict[str, Any]] = None,
    reviewer_id: Optional[str] = None,
    review_notes: Optional[str] = None,
    rolled_back_from_version: Optional[int] = None,
) -> Dict[str, Any]:
    """Inserts a version entry and corresponding audit log record within an active transaction."""
    ensure_company_guide_versioning_tables(conn)
    clean_author = (author_id or "").strip() or "admin"
    clean_reason = (reason or "").strip() or f"Company guide {change_type}"
    clean_status = status if status in {"pending", "approved", "rejected"} else "approved"

    ver_num = _next_version_number(conn, company_id)
    ver_id = str(uuid.uuid4())
    now_iso = _utc_now_iso()
    reviewed_at = now_iso if clean_status == "approved" else None
    final_reviewer = (reviewer_id or clean_author) if clean_status == "approved" else None

    diffs = compute_snapshot_diff(previous_snapshot, snapshot)

    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO company_guide_versions (
            id, company_id, company_name, version_number, snapshot_json,
            diff_summary_json, change_type, author_id, reason, status,
            reviewer_id, review_notes, reviewed_at, rolled_back_from_version, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ver_id,
        company_id,
        company_name,
        ver_num,
        json.dumps(snapshot),
        json.dumps(diffs),
        change_type,
        clean_author,
        clean_reason,
        clean_status,
        final_reviewer,
        review_notes,
        reviewed_at,
        rolled_back_from_version,
        now_iso,
    ))

    audit_action = (
        "change_submitted"
        if clean_status == "pending"
        else ("rollback" if change_type == "rollback" else "version_created")
    )
    record_company_guide_audit_log(
        conn=conn,
        company_id=company_id,
        company_name=company_name,
        action=audit_action,
        actor_id=clean_author,
        version_number=ver_num,
        reason=clean_reason,
        details={
            "change_type": change_type,
            "status": clean_status,
            "changed_fields": [d["field"] for d in diffs],
            "rolled_back_from_version": rolled_back_from_version,
        },
    )

    cursor.execute("SELECT * FROM company_guide_versions WHERE id = ?", (ver_id,))
    row = cursor.fetchone()
    return _format_version_row(row)


def apply_snapshot_to_company_profile(
    conn: sqlite3.Connection,
    company_id: str,
    snapshot: Dict[str, Any],
    version_number: int,
    approval_status: str = "approved",
) -> None:
    """Applies a version snapshot directly onto the live `company_profiles` row."""
    now_iso = _utc_now_iso()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE company_profiles
        SET company_name = ?,
            industry = ?,
            website_url = ?,
            careers_url = ?,
            logo_url = ?,
            overview = ?,
            hiring_tier = ?,
            hiring_workflow_json = ?,
            primary_tech_stack_json = ?,
            typical_ctc_range = ?,
            headquarters = ?,
            eligibility = ?,
            notes = ?,
            drive_date = ?,
            is_active = ?,
            source_name = ?,
            source_url = ?,
            verification_status = ?,
            last_updated = ?,
            approval_status = ?,
            current_version = ?,
            updated_at = ?
        WHERE id = ?
    """, (
        snapshot.get("company_name"),
        snapshot.get("industry") or "Technology",
        snapshot.get("website_url"),
        snapshot.get("careers_url"),
        snapshot.get("logo_url"),
        snapshot.get("overview"),
        snapshot.get("hiring_tier") or "Tier 1",
        json.dumps(snapshot.get("hiring_workflow") or []),
        json.dumps(snapshot.get("primary_tech_stack") or []),
        snapshot.get("typical_ctc_range"),
        snapshot.get("headquarters"),
        snapshot.get("eligibility"),
        snapshot.get("notes"),
        snapshot.get("drive_date"),
        1 if snapshot.get("is_active", True) else 0,
        snapshot.get("source_name"),
        snapshot.get("source_url"),
        snapshot.get("verification_status") or "verified",
        snapshot.get("last_updated"),
        approval_status,
        version_number,
        now_iso,
        company_id,
    ))


def get_company_guide_version(version_id: str) -> Optional[Dict[str, Any]]:
    """Fetches a single version record by ID."""
    if not version_id:
        return None
    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM company_guide_versions WHERE id = ?", (version_id,))
        row = cursor.fetchone()
        return _format_version_row(row) if row else None


def get_company_guide_version_by_number(company_id: str, version_number: int) -> Optional[Dict[str, Any]]:
    """Fetches a specific version number for a company."""
    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM company_guide_versions WHERE company_id = ? AND version_number = ?",
            (company_id, int(version_number)),
        )
        row = cursor.fetchone()
        return _format_version_row(row) if row else None


def list_company_guide_versions(
    company_id: str,
    status: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Returns version history for a company ordered newest-first."""
    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        query = "SELECT * FROM company_guide_versions WHERE company_id = ?"
        params: List[Any] = [company_id]
        if status and status.strip().lower() != "all":
            query += " AND status = ?"
            params.append(status.strip().lower())
        query += " ORDER BY version_number DESC"
        cursor.execute(query, params)
        return [_format_version_row(r) for r in cursor.fetchall()]


def list_pending_company_guide_versions() -> List[Dict[str, Any]]:
    """Lists all pending company guide edits awaiting second-admin review."""
    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM company_guide_versions WHERE status = 'pending' ORDER BY created_at ASC"
        )
        return [_format_version_row(r) for r in cursor.fetchall()]


def list_company_guide_audit_logs(
    company_id: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Returns audit log entries for a company or across all companies."""
    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        if company_id:
            cursor.execute(
                "SELECT * FROM company_guide_audit_logs WHERE company_id = ? ORDER BY created_at DESC LIMIT ?",
                (company_id, int(limit)),
            )
        else:
            cursor.execute(
                "SELECT * FROM company_guide_audit_logs ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            )
        return [_format_audit_row(r) for r in cursor.fetchall()]


def approve_company_guide_version(
    version_id: str,
    reviewer_id: str,
    review_notes: str = "",
    enforce_two_admin: bool = True,
) -> Dict[str, Any]:
    """
    Approves a pending company guide version and publishes it live.
    Enforces two-admin separation (`reviewer_id != author_id`) when `enforce_two_admin=True`.
    """
    clean_reviewer = (reviewer_id or "").strip()
    if not clean_reviewer:
        raise ValueError("reviewer_id is required to approve a pending version.")

    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM company_guide_versions WHERE id = ?", (version_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Company guide version '{version_id}' not found.")

        version = _format_version_row(row)
        if version["status"] != "pending":
            raise ValueError(f"Version v{version['version_number']} is '{version['status']}', not pending review.")

        if enforce_two_admin and clean_reviewer.lower() == str(version["author_id"]).strip().lower():
            raise PermissionError(
                "A second admin must approve pending company guide changes (author cannot self-approve)."
            )

        snapshot = dict(version["snapshot"])
        snapshot["is_active"] = True
        now_iso = _utc_now_iso()

        apply_snapshot_to_company_profile(
            conn=conn,
            company_id=version["company_id"],
            snapshot=snapshot,
            version_number=version["version_number"],
            approval_status="approved",
        )

        cursor.execute("""
            UPDATE company_guide_versions
            SET status = 'approved',
                reviewer_id = ?,
                review_notes = ?,
                reviewed_at = ?
            WHERE id = ?
        """, (
            clean_reviewer,
            (review_notes or "").strip() or "Approved after review",
            now_iso,
            version_id,
        ))

        record_company_guide_audit_log(
            conn=conn,
            company_id=version["company_id"],
            company_name=snapshot.get("company_name") or version["company_name"],
            action="change_approved",
            actor_id=clean_reviewer,
            version_number=version["version_number"],
            reason=(review_notes or "").strip() or "Approved pending company guide version",
            details={"author_id": version["author_id"], "version_id": version_id},
        )
        conn.commit()

        cursor.execute("SELECT * FROM company_guide_versions WHERE id = ?", (version_id,))
        return _format_version_row(cursor.fetchone())


def reject_company_guide_version(
    version_id: str,
    reviewer_id: str,
    review_notes: str = "",
) -> Dict[str, Any]:
    """Rejects a pending company guide version without altering live student-facing data."""
    clean_reviewer = (reviewer_id or "").strip() or "admin"
    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM company_guide_versions WHERE id = ?", (version_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Company guide version '{version_id}' not found.")

        version = _format_version_row(row)
        if version["status"] != "pending":
            raise ValueError(f"Version v{version['version_number']} is '{version['status']}', not pending review.")

        now_iso = _utc_now_iso()
        final_notes = (review_notes or "").strip() or "Rejected during admin review"
        cursor.execute("""
            UPDATE company_guide_versions
            SET status = 'rejected',
                reviewer_id = ?,
                review_notes = ?,
                reviewed_at = ?
            WHERE id = ?
        """, (clean_reviewer, final_notes, now_iso, version_id))

        record_company_guide_audit_log(
            conn=conn,
            company_id=version["company_id"],
            company_name=version["company_name"],
            action="change_rejected",
            actor_id=clean_reviewer,
            version_number=version["version_number"],
            reason=final_notes,
            details={"author_id": version["author_id"], "version_id": version_id},
        )
        conn.commit()

        cursor.execute("SELECT * FROM company_guide_versions WHERE id = ?", (version_id,))
        return _format_version_row(cursor.fetchone())


def rollback_company_guide(
    company_id: str,
    target_version: Optional[int] = None,
    target_version_id: Optional[str] = None,
    actor_id: str = "admin",
    reason: str = "Rollback to previous approved version",
) -> Dict[str, Any]:
    """
    Restores a company guide to a prior approved version, records a new rollback
    version entry, and logs the rollback in `company_guide_audit_logs`.
    """
    clean_actor = (actor_id or "").strip() or "admin"
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise ValueError("A rollback reason is required.")

    with get_db_connection() as conn:
        ensure_company_guide_versioning_tables(conn)
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM company_profiles WHERE id = ?", (company_id,))
        live_row = cursor.fetchone()
        if not live_row:
            raise ValueError(f"Company profile '{company_id}' not found.")

        live_dict = dict(live_row)
        live_snapshot = extract_company_snapshot(live_dict)

        if target_version_id:
            cursor.execute(
                "SELECT * FROM company_guide_versions WHERE id = ? AND company_id = ?",
                (target_version_id, company_id),
            )
        elif target_version is not None:
            cursor.execute(
                "SELECT * FROM company_guide_versions WHERE company_id = ? AND version_number = ?",
                (company_id, int(target_version)),
            )
        else:
            # Default to previous approved version prior to the latest one
            cursor.execute(
                "SELECT * FROM company_guide_versions "
                "WHERE company_id = ? AND status = 'approved' "
                "ORDER BY version_number DESC LIMIT 1 OFFSET 1",
                (company_id,),
            )

        target_row = cursor.fetchone()
        if not target_row:
            raise ValueError("Target version for rollback was not found.")

        target_ver = _format_version_row(target_row)
        if target_ver["status"] != "approved":
            raise ValueError(f"Cannot roll back to non-approved version v{target_ver['version_number']}.")

        restored_snapshot = dict(target_ver["snapshot"])
        restored_snapshot["is_active"] = True

        rollback_ver = record_company_guide_version(
            conn=conn,
            company_id=company_id,
            company_name=restored_snapshot.get("company_name") or target_ver["company_name"],
            snapshot=restored_snapshot,
            author_id=clean_actor,
            reason=clean_reason,
            change_type="rollback",
            status="approved",
            previous_snapshot=live_snapshot,
            reviewer_id=clean_actor,
            review_notes=f"Rolled back to v{target_ver['version_number']}",
            rolled_back_from_version=target_ver["version_number"],
        )

        apply_snapshot_to_company_profile(
            conn=conn,
            company_id=company_id,
            snapshot=restored_snapshot,
            version_number=rollback_ver["version_number"],
            approval_status="approved",
        )
        conn.commit()

    return {
        "company_id": company_id,
        "restored_from_version": target_ver["version_number"],
        "version": rollback_ver,
        "snapshot": restored_snapshot,
    }
