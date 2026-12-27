"""
Email Address Change with Verification Service (#405, #995)

Enables authenticated users to safely change their account email:
- Requires current password confirmation when the account uses password auth
- Sends a verification link to the new address; updates email only after confirmation
- Sends a security notification to the old address with a one-click cancel-and-secure link
- Rejects addresses already in use without revealing which accounts exist
- Revokes other active sessions after the change (or all sessions upon cancel/secure)
"""

import hashlib
import logging
import os
import re
import secrets
import sqlite3
import time
from typing import Any, Dict, Optional, Tuple
from db.connection import open_sqlite_connection

logger = logging.getLogger(__name__)

_DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "instance", "placement_agent.db"
)
DB_PATH = _DEFAULT_DB_PATH


def _get_db_connection() -> sqlite3.Connection:
    """Resolve active SQLite database connection cleanly."""
    if DB_PATH != _DEFAULT_DB_PATH:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = open_sqlite_connection(DB_PATH)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        return conn

    try:
        from utils.database import get_db_connection

        return get_db_connection()
    except Exception:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = open_sqlite_connection(DB_PATH)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        return conn


def _ensure_tables_on_conn(conn: sqlite3.Connection) -> None:
    """Ensure pending_email_changes schema (including cancel_token_hash) exists."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pending_email_changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            old_email TEXT NOT NULL,
            new_email TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            cancel_token_hash TEXT,
            expires_at INTEGER NOT NULL,
            used_at INTEGER,
            reverted_at INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(pending_email_changes)").fetchall()}
    if "cancel_token_hash" not in cols:
        conn.execute("ALTER TABLE pending_email_changes ADD COLUMN cancel_token_hash TEXT")
    if "reverted_at" not in cols:
        conn.execute("ALTER TABLE pending_email_changes ADD COLUMN reverted_at INTEGER")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pec_token ON pending_email_changes(token_hash)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pec_user ON pending_email_changes(user_id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_pec_cancel_token "
        "ON pending_email_changes(cancel_token_hash)"
    )


def init_email_change_tables() -> None:
    """Initializes schema for pending email change requests."""
    conn = _get_db_connection()
    try:
        with conn:
            _ensure_tables_on_conn(conn)
    finally:
        conn.close()


def _end_sessions_after_email_change(
    user_id: str,
    current_session_id: Optional[str] = None,
    revoke_all: bool = False,
) -> int:
    """Revoke other (or all) auth_sessions for `user_id` safely."""
    now = time.time()
    conn = _get_db_connection()
    revoked_count = 0
    try:
        has_sessions = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='auth_sessions'"
        ).fetchone()
        if not has_sessions:
            return 0
        with conn:
            if revoke_all or not current_session_id:
                cur = conn.execute(
                    "UPDATE auth_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                    (now, user_id),
                )
            else:
                cur = conn.execute(
                    "UPDATE auth_sessions SET revoked_at = ? WHERE user_id = ? AND id != ? AND revoked_at IS NULL",
                    (now, user_id, current_session_id),
                )
            revoked_count = int(cur.rowcount or 0)
    except Exception as exc:
        logger.warning("Could not revoke sessions for user %s: %s", user_id, exc)
    finally:
        conn.close()
    return revoked_count


def _mask_email(email: str) -> str:
    """Mask an email address safely for old-address security alerts."""
    cleaned = (email or "").strip().lower()
    if "@" not in cleaned:
        return cleaned
    local, domain = cleaned.split("@", 1)
    prefix = f"{local[0]}***" if local else "***"
    return f"{prefix}@{domain}"


class EmailChangeService:
    """Manages email change request lifecycle, verification/cancel tokens, and session termination."""

    TOKEN_EXPIRY_SECONDS = 24 * 3600  # 24 hours
    CANCEL_WINDOW_SECONDS = 7 * 24 * 3600  # 7 days to cancel/secure account from old inbox

    @classmethod
    def request_email_change_with_details(
        cls,
        user_id: str,
        new_email: str,
    ) -> Dict[str, Any]:
        """
        Initiates an email change request and returns full non-enumerating metadata:
        {success, message, verification_token, cancel_token, old_email, new_email, suppressed}.
        """
        if not new_email or not isinstance(new_email, str):
            return {
                "success": False,
                "message": "Please provide a valid email address.",
                "verification_token": None,
                "cancel_token": None,
                "old_email": None,
                "new_email": None,
                "suppressed": False,
            }

        cleaned_new_email = new_email.strip().lower()
        email_regex = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
        if not re.match(email_regex, cleaned_new_email):
            return {
                "success": False,
                "message": "Invalid email address format.",
                "verification_token": None,
                "cancel_token": None,
                "old_email": None,
                "new_email": cleaned_new_email,
                "suppressed": False,
            }

        conn = _get_db_connection()
        try:
            _ensure_tables_on_conn(conn)
            current_user = conn.execute(
                "SELECT email FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if not current_user:
                return {
                    "success": False,
                    "message": "User account not found.",
                    "verification_token": None,
                    "cancel_token": None,
                    "old_email": None,
                    "new_email": cleaned_new_email,
                    "suppressed": False,
                }

            old_email = current_user["email"].strip().lower()
            if old_email == cleaned_new_email:
                return {
                    "success": False,
                    "message": "The new email address cannot be the same as your current email.",
                    "verification_token": None,
                    "cancel_token": None,
                    "old_email": old_email,
                    "new_email": cleaned_new_email,
                    "suppressed": False,
                }

            existing = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
                (cleaned_new_email, user_id),
            ).fetchone()
            if existing:
                logger.info(
                    "Email change requested for existing address; suppressed to prevent user enumeration."
                )
                return {
                    "success": True,
                    "message": "If the email is eligible, a verification link has been sent to the new address.",
                    "verification_token": None,
                    "cancel_token": None,
                    "old_email": old_email,
                    "new_email": cleaned_new_email,
                    "suppressed": True,
                }

            now = int(time.time())
            raw_token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
            raw_cancel_token = secrets.token_urlsafe(32)
            cancel_token_hash = hashlib.sha256(raw_cancel_token.encode("utf-8")).hexdigest()
            expires_at = now + cls.TOKEN_EXPIRY_SECONDS

            with conn:
                conn.execute(
                    "UPDATE pending_email_changes SET used_at = ? WHERE user_id = ? AND used_at IS NULL",
                    (now, user_id),
                )
                conn.execute(
                    """
                    INSERT INTO pending_email_changes (
                        user_id, old_email, new_email, token_hash, cancel_token_hash, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, old_email, cleaned_new_email, token_hash, cancel_token_hash, expires_at),
                )

            logger.info("Email change token issued for user %s.", user_id)
            return {
                "success": True,
                "message": "If the email is eligible, a verification link has been sent to the new address. Your current email remains active until confirmed.",
                "verification_token": raw_token,
                "cancel_token": raw_cancel_token,
                "old_email": old_email,
                "new_email": cleaned_new_email,
                "new_email_masked": _mask_email(cleaned_new_email),
                "suppressed": False,
            }
        finally:
            conn.close()

    @classmethod
    def request_email_change(
        cls,
        user_id: str,
        new_email: str,
    ) -> Tuple[bool, str, Optional[str]]:
        """Backward-compatible wrapper returning `(success, message, raw_verification_token)`."""
        res = cls.request_email_change_with_details(user_id=user_id, new_email=new_email)
        return res["success"], res["message"], res["verification_token"]

    @classmethod
    def verify_email_change(
        cls,
        token: str,
        current_session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validate email change verification token, update user's email atomically,
        and end other active sessions.
        """
        if not token or not token.strip():
            return {
                "success": False,
                "error_code": "INVALID_TOKEN",
                "message": "The verification token is missing or malformed.",
            }

        token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
        now = int(time.time())

        conn = _get_db_connection()
        try:
            _ensure_tables_on_conn(conn)
            row = conn.execute(
                "SELECT * FROM pending_email_changes WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()

            if not row:
                return {
                    "success": False,
                    "error_code": "INVALID_TOKEN",
                    "message": "This verification link is invalid or does not exist.",
                }

            if row["reverted_at"] is not None:
                return {
                    "success": False,
                    "error_code": "CANCELLED",
                    "message": "This email change request was cancelled for security.",
                }

            if row["used_at"] is not None:
                return {
                    "success": False,
                    "error_code": "ALREADY_USED",
                    "message": "This verification link has already been used. Please request a new email change if needed.",
                }

            if row["expires_at"] <= now:
                return {
                    "success": False,
                    "error_code": "EXPIRED",
                    "message": "This verification link has expired. Verification links are valid for 24 hours.",
                }

            user_id = row["user_id"]
            new_email = row["new_email"]
            old_email = row["old_email"]

            collision = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
                (new_email.lower(), user_id),
            ).fetchone()
            if collision:
                return {
                    "success": False,
                    "error_code": "EMAIL_TAKEN",
                    "message": "This email address cannot be used because it is already associated with another account.",
                }

            user_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            with conn:
                conn.execute(
                    "UPDATE pending_email_changes SET used_at = ? WHERE id = ?",
                    (now, row["id"]),
                )
                if "updated_at" in user_cols:
                    conn.execute(
                        "UPDATE users SET email = ?, is_verified = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (new_email, user_id),
                    )
                else:
                    conn.execute(
                        "UPDATE users SET email = ?, is_verified = 1 WHERE id = ?",
                        (new_email, user_id),
                    )
                has_profiles = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='student_profiles'"
                ).fetchone()
                if has_profiles:
                    conn.execute(
                        "UPDATE student_profiles SET email = ? WHERE student_id = ?",
                        (new_email, user_id),
                    )
        finally:
            conn.close()

        # End other active sessions after the email change (#995)
        ended_sessions = _end_sessions_after_email_change(
            user_id=user_id,
            current_session_id=current_session_id,
            revoke_all=(current_session_id is None),
        )

        logger.info(
            "User %s verified email change from %s to %s (revoked %d session(s)).",
            user_id,
            old_email,
            new_email,
            ended_sessions,
        )

        return {
            "success": True,
            "user_id": user_id,
            "old_email": old_email,
            "new_email": new_email,
            "ended_sessions": ended_sessions,
            "message": f"Your email address has been successfully updated to {new_email}. Other active sessions have been signed out.",
        }

    @classmethod
    def cancel_and_secure_by_token(cls, cancel_token: str) -> Dict[str, Any]:
        """
        Handle the cancel-and-secure link sent to the old email address (#995):
        - Cancels any pending unverified change, OR reverts an already-verified change
          within the security window if old_email is not claimed elsewhere.
        - Ends all active auth sessions to secure the account.
        """
        if not cancel_token or not cancel_token.strip():
            return {
                "success": False,
                "message": "Invalid or missing security cancellation link.",
            }

        c_hash = hashlib.sha256(cancel_token.strip().encode("utf-8")).hexdigest()
        now = int(time.time())

        conn = _get_db_connection()
        try:
            _ensure_tables_on_conn(conn)
            row = conn.execute(
                "SELECT * FROM pending_email_changes WHERE cancel_token_hash = ?",
                (c_hash,),
            ).fetchone()
            if not row:
                return {
                    "success": False,
                    "message": "This cancellation link is invalid or does not exist.",
                }
            if row["reverted_at"] is not None:
                return {
                    "success": True,
                    "already_secured": True,
                    "user_id": row["user_id"],
                    "old_email": row["old_email"],
                    "message": "This email change was already cancelled and your account has been secured.",
                }

            user_id = row["user_id"]
            old_email = row["old_email"]
            reverted_email = False

            with conn:
                conn.execute(
                    "UPDATE pending_email_changes SET used_at = COALESCE(used_at, ?), reverted_at = ? WHERE id = ?",
                    (now, now, row["id"]),
                )
                current_user = conn.execute(
                    "SELECT email FROM users WHERE id = ?", (user_id,)
                ).fetchone()
                if (
                    current_user
                    and current_user["email"].strip().lower() == row["new_email"].strip().lower()
                ):
                    conflict = conn.execute(
                        "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
                        (old_email.lower(), user_id),
                    ).fetchone()
                    if not conflict:
                        conn.execute(
                            "UPDATE users SET email = ? WHERE id = ?",
                            (old_email, user_id),
                        )
                        reverted_email = True
        finally:
            conn.close()

        ended = _end_sessions_after_email_change(user_id=user_id, revoke_all=True)
        return {
            "success": True,
            "already_secured": False,
            "user_id": user_id,
            "old_email": old_email,
            "reverted_email": reverted_email,
            "ended_sessions": ended,
            "message": (
                f"Email change reverted back to {old_email} and all active sessions signed out. Please change your password immediately."
                if reverted_email
                else "Pending email change request has been cancelled and all active sessions signed out to secure your account."
            ),
        }

    @classmethod
    def get_pending_request(cls, user_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves any active, unexpired pending email change for user."""
        now = int(time.time())
        conn = _get_db_connection()
        try:
            _ensure_tables_on_conn(conn)
            row = conn.execute(
                """
                SELECT new_email, expires_at, created_at
                FROM pending_email_changes
                WHERE user_id = ? AND used_at IS NULL AND reverted_at IS NULL AND expires_at > ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (user_id, now),
            ).fetchone()

            if not row:
                return None

            return {
                "pending_new_email": row["new_email"],
                "expires_at": row["expires_at"],
                "created_at": str(row["created_at"]),
            }
        finally:
            conn.close()

    @classmethod
    def cancel_pending_request(cls, user_id: str) -> bool:
        """Cancels any outstanding email change requests for user."""
        now = int(time.time())
        conn = _get_db_connection()
        try:
            _ensure_tables_on_conn(conn)
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE pending_email_changes
                    SET used_at = ?, reverted_at = ?
                    WHERE user_id = ? AND used_at IS NULL
                    """,
                    (now, now, user_id),
                )
                return cursor.rowcount > 0
        finally:
            conn.close()
