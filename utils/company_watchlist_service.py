"""
Company Watchlist & Follow Notification Service (#916).
=======================================================
Allows students to follow companies, view their private watchlist with latest updates,
and triggers in-app (and optional email) notifications when a followed company's
profile details, drive date, or approved interview experiences change.

Key Rules & Features:
1. Follow / Unfollow with configurable per-user limit (default 15 companies).
2. Private watchlist access: only the owner sees their followed companies and alerts.
3. Event-based change notifications:
   - Profile update (overview, tech stack, hiring tier, etc.)
   - Drive date update / scheduling
   - Approved interview experience added
4. Exactly one notification per change event per follower (deduplicated by change fingerprint).
5. Respects student notification preferences and optionally dispatches email via EmailService.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from utils.database import get_db_connection, get_user_by_id
from utils.in_app_notification_service import InAppNotificationCenterService
from utils.notification_preferences_manager import is_notification_allowed

logger = logging.getLogger(__name__)

# Default limit of followed companies per candidate
MAX_WATCHLIST_LIMIT = 15


def ensure_watchlist_tables(conn: Optional[sqlite3.Connection] = None) -> None:
    """Creates the user_company_watchlist and company_change_notifications tables if they do not exist."""
    def _create(c: sqlite3.Connection) -> None:
        cursor = c.cursor()
        # Table 1: user_company_watchlist
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_company_watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                company_id TEXT NOT NULL,
                company_name TEXT NOT NULL,
                followed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_viewed_at TIMESTAMP,
                notes TEXT,
                UNIQUE(student_id, company_id)
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_watchlist_student ON user_company_watchlist(student_id, followed_at DESC)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_watchlist_company ON user_company_watchlist(company_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_watchlist_company_name ON user_company_watchlist(company_name)")

        # Table 2: company_change_notifications (tracks processed changes to prevent duplicate notifications)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS company_change_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id TEXT NOT NULL,
                change_type TEXT NOT NULL,
                change_fingerprint TEXT NOT NULL,
                change_summary TEXT NOT NULL,
                details_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company_id, change_fingerprint)
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_change_events_company ON company_change_events(company_id, created_at DESC)")
        c.commit()

    if conn is not None:
        _create(conn)
    else:
        with get_db_connection() as connection:
            _create(connection)


class CompanyWatchlistService:
    """Manages following, unfollowing, listing watchlists, and triggering follower notifications."""

    def __init__(self, max_limit: int = MAX_WATCHLIST_LIMIT):
        self.max_limit = max_limit
        ensure_watchlist_tables()
        self.notification_service = InAppNotificationCenterService()

    def follow_company(
        self,
        student_id: str,
        company_id: str,
        company_name: str
    ) -> Dict[str, Any]:
        """
        Follow a company. Enforces per-user max limit.
        Returns dict with status and details.
        """
        if not student_id or not str(student_id).strip():
            raise ValueError("Student ID is required to follow a company.")
        if not company_id or not str(company_id).strip():
            raise ValueError("Company ID is required to follow a company.")
        if not company_name or not str(company_name).strip():
            raise ValueError("Company name is required to follow a company.")

        clean_student = str(student_id).strip()
        clean_company_id = str(company_id).strip()
        clean_company_name = str(company_name).strip()

        with get_db_connection() as conn:
            ensure_watchlist_tables(conn)
            cursor = conn.cursor()

            # Check if already following
            cursor.execute(
                "SELECT id, followed_at FROM user_company_watchlist WHERE student_id = ? AND company_id = ?",
                (clean_student, clean_company_id)
            )
            existing = cursor.fetchone()
            if existing:
                return {
                    "status": "already_following",
                    "message": f"You are already following {clean_company_name}.",
                    "followed": True,
                    "company_id": clean_company_id,
                    "company_name": clean_company_name,
                }

            # Check limit
            cursor.execute(
                "SELECT COUNT(*) as count FROM user_company_watchlist WHERE student_id = ?",
                (clean_student,)
            )
            row = cursor.fetchone()
            current_count = row["count"] if isinstance(row, (dict, sqlite3.Row)) else row[0]

            if current_count >= self.max_limit:
                raise ValueError(
                    f"Watchlist limit reached ({self.max_limit} companies). "
                    "Unfollow an existing company before following a new one."
                )

            now_iso = datetime.now(timezone.utc).isoformat()
            cursor.execute(
                """
                INSERT INTO user_company_watchlist (student_id, company_id, company_name, followed_at)
                VALUES (?, ?, ?, ?)
                """,
                (clean_student, clean_company_id, clean_company_name, now_iso)
            )
            conn.commit()

        return {
            "status": "success",
            "message": f"Successfully followed {clean_company_name}.",
            "followed": True,
            "company_id": clean_company_id,
            "company_name": clean_company_name,
            "current_count": current_count + 1,
            "limit": self.max_limit,
        }

    def unfollow_company(self, student_id: str, company_id: str) -> Dict[str, Any]:
        """Unfollow a company from student's watchlist."""
        if not student_id or not company_id:
            raise ValueError("Student ID and Company ID are required.")

        clean_student = str(student_id).strip()
        clean_company_id = str(company_id).strip()

        with get_db_connection() as conn:
            ensure_watchlist_tables(conn)
            cursor = conn.cursor()

            cursor.execute(
                "DELETE FROM user_company_watchlist WHERE student_id = ? AND company_id = ?",
                (clean_student, clean_company_id)
            )
            deleted = cursor.rowcount > 0
            conn.commit()

        return {
            "status": "success" if deleted else "not_found",
            "message": "Company removed from watchlist." if deleted else "Company was not in your watchlist.",
            "followed": False,
            "company_id": clean_company_id,
        }

    def is_following(self, student_id: str, company_id: str) -> bool:
        """Checks if a student follows a specific company."""
        if not student_id or not company_id:
            return False

        with get_db_connection() as conn:
            ensure_watchlist_tables(conn)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT 1 FROM user_company_watchlist WHERE student_id = ? AND company_id = ?",
                (str(student_id).strip(), str(company_id).strip())
            )
            return cursor.fetchone() is not None

    def get_watchlist(self, student_id: str) -> List[Dict[str, Any]]:
        """
        Retrieves the private watchlist for a student, enriched with company details
        and latest update date/status.
        """
        if not student_id:
            return []

        clean_student = str(student_id).strip()

        with get_db_connection() as conn:
            ensure_watchlist_tables(conn)
            cursor = conn.cursor()

            cursor.execute("""
                SELECT w.id as watchlist_id, w.company_id, w.company_name, w.followed_at, w.last_viewed_at,
                       cp.industry, cp.hiring_tier, cp.drive_date, cp.updated_at, cp.last_updated,
                       cp.overview, cp.careers_url, cp.website_url, cp.typical_ctc_range
                FROM user_company_watchlist w
                LEFT JOIN company_profiles cp ON w.company_id = cp.id
                WHERE w.student_id = ?
                ORDER BY w.followed_at DESC
            """, (clean_student,))

            rows = cursor.fetchall()

        results = []
        for r in rows:
            item = dict(r)
            # Determine effective latest update timestamp
            latest_update = item.get("updated_at") or item.get("last_updated") or item.get("followed_at")
            item["latest_update_display"] = latest_update[:10] if latest_update else "Recently"
            results.append(item)

        return results

    def get_followed_company_ids(self, student_id: str) -> List[str]:
        """Returns set/list of company IDs followed by student for quick UI lookups."""
        if not student_id:
            return []

        with get_db_connection() as conn:
            ensure_watchlist_tables(conn)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT company_id FROM user_company_watchlist WHERE student_id = ?",
                (str(student_id).strip(),)
            )
            return [row["company_id"] for row in cursor.fetchall()]

    def notify_followers_of_change(
        self,
        company_id: str,
        company_name: str,
        change_type: str,
        change_summary: str,
        details: Optional[Dict[str, Any]] = None
    ) -> int:
        """
        Notifies all followers of a company when an update occurs (profile, drive_date, experience).
        Ensures exactly ONE notification per unique change event using a fingerprint hash.
        Returns number of followers notified.
        """
        if not company_id or not change_type or not change_summary:
            return 0

        clean_comp_id = str(company_id).strip()
        clean_comp_name = str(company_name).strip()
        details = details or {}

        # Compute deterministic change fingerprint
        raw_fingerprint = f"{clean_comp_id}:{change_type}:{change_summary}:{json.dumps(details, sort_keys=True)}"
        fingerprint = hashlib.sha256(raw_fingerprint.encode("utf-8")).hexdigest()

        with get_db_connection() as conn:
            ensure_watchlist_tables(conn)
            cursor = conn.cursor()

            # Record change event - if duplicate fingerprint, fail silently and return 0
            try:
                now_iso = datetime.now(timezone.utc).isoformat()
                cursor.execute("""
                    INSERT INTO company_change_events (company_id, change_type, change_fingerprint, change_summary, details_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (clean_comp_id, change_type, fingerprint, change_summary, json.dumps(details), now_iso))
                conn.commit()
            except sqlite3.IntegrityError:
                logger.info("Change event already notified for company %s (fingerprint: %s)", clean_comp_id, fingerprint[:8])
                return 0

            # Find all followers
            cursor.execute("""
                SELECT student_id FROM user_company_watchlist WHERE company_id = ? OR company_name = ?
            """, (clean_comp_id, clean_comp_name))
            followers = [r["student_id"] for r in cursor.fetchall()]

        if not followers:
            return 0

        notified_count = 0
        action_url = f"/companies?search={clean_comp_name}"
        category_map = {
            "profile_update": "placement_drive_alerts",
            "drive_date_update": "placement_drive_alerts",
            "approved_experience": "placement_drive_alerts",
        }
        pref_category = category_map.get(change_type, "placement_drive_alerts")

        for student_id in followers:
            # Check in-app notification preference
            try:
                if is_notification_allowed(student_id, pref_category, channel="in_app"):
                    title = f"Update from {clean_comp_name}"
                    message = change_summary
                    self.notification_service.create_notification(
                        student_id=student_id,
                        title=title,
                        message=message,
                        category=pref_category,
                        priority="normal",
                        action_url=action_url,
                    )
                    notified_count += 1

                # Check optional email preference
                if is_notification_allowed(student_id, pref_category, channel="email"):
                    self._dispatch_optional_email(student_id, clean_comp_name, change_summary, action_url)

            except Exception as e:
                logger.warning("Error notifying follower %s for company %s: %s", student_id, clean_comp_id, e)

        return notified_count

    def _dispatch_optional_email(
        self,
        student_id: str,
        company_name: str,
        change_summary: str,
        action_url: str
    ) -> None:
        """Sends an email notification if student has an email registered and enabled."""
        try:
            user = get_user_by_id(student_id)
            if not user or not user.get("email"):
                return

            from utils.email_service import EmailNotificationService
            email_svc = EmailNotificationService()

            subject = f"Company Watchlist Update: {company_name}"
            content = f"<p>A company on your watchlist, <strong>{company_name}</strong>, has an update:</p>"
            content += f"<blockquote>{change_summary}</blockquote>"
            content += f"<p><a href='{action_url}'>View Company Profile & Details</a></p>"

            email_svc.send_email(
                recipient_email=user["email"],
                subject=subject,
                html_content=content,
                user_id=student_id,
                category="placement_drive_alerts",
            )
        except Exception as e:
            logger.debug("Optional email dispatch skipped or failed for student %s: %s", student_id, e)
