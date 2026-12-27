import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

DOCUMENT_STATUSES: Dict[str, str] = {
    "pending": "Pending",
    "ready": "Ready (In Folder / Scanned)",
    "verified": "Verified (Original + Copies Checked)",
}

DOCUMENT_CATEGORIES: Dict[str, str] = {
    "identity_kyc": "Identity & KYC (India)",
    "academic_credentials": "Academic Marksheets & Certificates",
    "campus_drive_kit": "Campus Drive & Interview Kit",
    "corporate_onboarding": "Corporate Onboarding & Payroll",
}

DEFAULT_INDIAN_PLACEMENT_DOCUMENTS: List[Dict[str, str]] = [
    {
        "title": "College Photo ID Card & Placement Cell Registration Slip",
        "category": "identity_kyc",
        "requirement_note": "Mandatory for campus gate entry, biometric attendance, and pre-placement check-in.",
    },
    {
        "title": "Aadhaar Card (Original + 2 Self-Attested Photocopies)",
        "category": "identity_kyc",
        "requirement_note": "Ensure mobile number is linked for e-KYC and EPFO UAN verification.",
    },
    {
        "title": "PAN Card (Original + 2 Photocopies)",
        "category": "identity_kyc",
        "requirement_note": "Required by HR for payroll setup, TDS compliance, and background verification.",
    },
    {
        "title": "Valid Indian Passport (or Passport Application Receipt)",
        "category": "identity_kyc",
        "requirement_note": "Requested by major IT services and product recruiters during offer onboarding.",
    },
    {
        "title": "Class 10th (SSC) Marksheet & Passing Certificate",
        "category": "academic_credentials",
        "requirement_note": "Primary date-of-birth and board percentage verification document.",
    },
    {
        "title": "Class 12th (HSC) / Diploma Marksheet & Passing Certificate",
        "category": "academic_credentials",
        "requirement_note": "Carry original plus 2 self-attested copies in a transparent folder.",
    },
    {
        "title": "All Semester B.E. / B.Tech Marksheets (Sem 1 to Latest)",
        "category": "academic_credentials",
        "requirement_note": "Include university CGPA-to-percentage conversion certificate if applicable.",
    },
    {
        "title": "College Bonafide Certificate & Gap Affidavit (If Applicable)",
        "category": "academic_credentials",
        "requirement_note": "Issued by Training & Placement / Registrar office for final-year students.",
    },
    {
        "title": "5 Printed Single-Column Resume Copies (Updated & Signed)",
        "category": "campus_drive_kit",
        "requirement_note": "Keep both hard copies in a clean folder and a PDF copy on phone/drive.",
    },
    {
        "title": "6 Recent Passport-Size Color Photographs (White Background)",
        "category": "campus_drive_kit",
        "requirement_note": "Write your name and college roll number lightly on the reverse side.",
    },
    {
        "title": "Internship Completion Certificates & Offer Letters",
        "category": "campus_drive_kit",
        "requirement_note": "Substantiates internship timelines listed on your resume.",
    },
    {
        "title": "Cancelled Cheque / Bank Passbook Front Page (Savings Account)",
        "category": "corporate_onboarding",
        "requirement_note": "Must display account holder name, account number, and IFSC code for stipend/salary credit.",
    },
]


class DocumentVaultError(Exception):
    """Raised when document checklist validation or lookup fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_document_vault_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS placement_document_vault (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            requirement_note TEXT NOT NULL DEFAULT '',
            is_custom INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_placement_doc_vault_user ON placement_document_vault(user_id)"
    )
    return conn


def _validate_status(raw_status: str) -> str:
    clean = (raw_status or "pending").strip().lower()
    if clean not in DOCUMENT_STATUSES:
        raise DocumentVaultError(
            f"Unsupported document status '{raw_status}'. "
            f"Valid options: {', '.join(DOCUMENT_STATUSES.keys())}."
        )
    return clean


def _validate_category(raw_category: str) -> str:
    clean = (raw_category or "campus_drive_kit").strip().lower()
    if clean not in DOCUMENT_CATEGORIES:
        raise DocumentVaultError(
            f"Unsupported document category '{raw_category}'. "
            f"Valid options: {', '.join(DOCUMENT_CATEGORIES.keys())}."
        )
    return clean


def ensure_default_documents_seeded(
    user_id: str,
    db_path: Optional[str] = None,
) -> None:
    """
    Seeds standard Indian campus placement and corporate onboarding documents
    for a user session if their vault is currently empty.
    """
    conn = get_document_vault_db_connection(db_path)
    try:
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM placement_document_vault WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if count_row and int(count_row["cnt"]) > 0:
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        for doc in DEFAULT_INDIAN_PLACEMENT_DOCUMENTS:
            conn.execute(
                """
                INSERT INTO placement_document_vault (
                    id, user_id, title, category, status, requirement_note, is_custom, updated_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, 0, ?)
                """,
                (
                    f"doc-{uuid.uuid4().hex[:12]}",
                    user_id,
                    doc["title"],
                    doc["category"],
                    doc["requirement_note"],
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _serialize_doc_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    item["category_label"] = DOCUMENT_CATEGORIES.get(item["category"], item["category"])
    item["status_label"] = DOCUMENT_STATUSES.get(item["status"], item["status"].title())
    item["is_custom"] = bool(item.get("is_custom"))
    return item


def get_document_vault_summary(
    user_id: str,
    category_filter: str = "all",
    status_filter: str = "all",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_default_documents_seeded(user_id=user_id, db_path=db_path)

    clean_cat = (category_filter or "all").strip().lower()
    if clean_cat != "all" and clean_cat not in DOCUMENT_CATEGORIES:
        raise DocumentVaultError(f"Unsupported category filter '{category_filter}'.")

    clean_status = (status_filter or "all").strip().lower()
    if clean_status != "all" and clean_status not in DOCUMENT_STATUSES:
        raise DocumentVaultError(f"Unsupported status filter '{status_filter}'.")

    conn = get_document_vault_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM placement_document_vault
            WHERE user_id = ?
            ORDER BY is_custom ASC, rowid ASC
            """,
            (user_id,),
        ).fetchall()
        all_items = [_serialize_doc_row(r) for r in rows]
    finally:
        conn.close()

    total_count = len(all_items)
    verified_count = sum(1 for d in all_items if d["status"] == "verified")
    ready_count = sum(1 for d in all_items if d["status"] == "ready")
    pending_count = sum(1 for d in all_items if d["status"] == "pending")
    completed_count = verified_count + ready_count
    readiness_pct = round((completed_count / total_count) * 100.0, 1) if total_count > 0 else 0.0

    filtered_items = all_items
    if clean_cat != "all":
        filtered_items = [d for d in filtered_items if d["category"] == clean_cat]
    if clean_status != "all":
        filtered_items = [d for d in filtered_items if d["status"] == clean_status]

    return {
        "categories": DOCUMENT_CATEGORIES,
        "statuses": DOCUMENT_STATUSES,
        "summary": {
            "total": total_count,
            "verified": verified_count,
            "ready": ready_count,
            "pending": pending_count,
            "readiness_pct": readiness_pct,
        },
        "items": filtered_items,
    }


def add_custom_document_item(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_default_documents_seeded(user_id=user_id, db_path=db_path)
    if not isinstance(payload, dict):
        raise DocumentVaultError("Invalid document payload.")

    title = str(payload.get("title") or "").strip()
    if not title:
        raise DocumentVaultError("Document title is required.")

    category = _validate_category(str(payload.get("category") or "campus_drive_kit"))
    status = _validate_status(str(payload.get("status") or "pending"))
    note = str(payload.get("requirement_note") or "").strip()[:400]

    doc_id = f"doc-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_document_vault_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO placement_document_vault (
                id, user_id, title, category, status, requirement_note, is_custom, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (doc_id, user_id, title[:180], category, status, note, now_iso),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM placement_document_vault WHERE id = ? AND user_id = ?",
            (doc_id, user_id),
        ).fetchone()
        return _serialize_doc_row(row)
    finally:
        conn.close()


def update_document_item_status(
    user_id: str,
    item_id: str,
    new_status: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    clean_status = _validate_status(new_status)
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_document_vault_db_connection(db_path)
    try:
        cursor = conn.execute(
            """
            UPDATE placement_document_vault
            SET status = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (clean_status, now_iso, item_id, user_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise DocumentVaultError("Document checklist item not found.", status_code=404)

        row = conn.execute(
            "SELECT * FROM placement_document_vault WHERE id = ? AND user_id = ?",
            (item_id, user_id),
        ).fetchone()
        return _serialize_doc_row(row)
    finally:
        conn.close()


def delete_document_item(
    user_id: str,
    item_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_document_vault_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM placement_document_vault WHERE id = ? AND user_id = ?",
            (item_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def render_printable_document_checklist_markdown(vault_data: Dict[str, Any]) -> str:
    summary = vault_data["summary"]
    lines: List[str] = [
        "# Campus Placement & Onboarding Document Verification Checklist",
        "",
        f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Overall Readiness:** **{summary['readiness_pct']}%** ({summary['verified']} Verified, {summary['ready']} Ready, {summary['pending']} Pending out of {summary['total']})",
        "",
    ]

    for cat_key, cat_label in vault_data["categories"].items():
        cat_items = [d for d in vault_data["items"] if d["category"] == cat_key]
        if not cat_items:
            continue
        lines.append(f"## {cat_label}")
        lines.append("")
        for doc in cat_items:
            box = "[x]" if doc["status"] in ("ready", "verified") else "[ ]"
            note_part = f" — _{doc['requirement_note']}_" if doc.get("requirement_note") else ""
            lines.append(
                f"- {box} **{doc['title']}** (`{doc['status_label']}`){note_part}"
            )
        lines.append("")

    return "\n".join(lines)
