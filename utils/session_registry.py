"""Server-side active session management and login-activity tracking helpers.

Supports listing active sessions (device, IP, last seen), revoking individual
or all-other sessions, recording login attempts, and flagging suspicious logins.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import secrets
from typing import Any, Dict, List, Optional


@dataclass
class ActiveSessionRecord:
    """Represents one authenticated device session for a user."""

    session_id: str
    user_id: str
    device_label: str
    ip_address: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    last_seen_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    is_current: bool = False
    revoked: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LoginAttemptRecord:
    """Audit record for a login attempt (succeeded or failed)."""

    user_id: str
    ip_address: str
    device_label: str
    success: bool
    suspicious: bool = False
    reason: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SessionRegistry:
    """In-memory session registry for active-session management flows."""

    def __init__(self) -> None:
        self._sessions: Dict[str, ActiveSessionRecord] = {}
        self._login_history: List[LoginAttemptRecord] = []

    def create_session(
        self,
        user_id: str,
        device_label: str,
        ip_address: str,
        mark_current: bool = True,
    ) -> ActiveSessionRecord:
        if mark_current:
            for existing in self._sessions.values():
                if existing.user_id == user_id:
                    existing.is_current = False

        sid = f"SES-{secrets.token_hex(8).upper()}"
        record = ActiveSessionRecord(
            session_id=sid,
            user_id=user_id.strip(),
            device_label=device_label.strip() or "Unknown Device",
            ip_address=ip_address.strip() or "0.0.0.0",
            is_current=mark_current,
        )
        self._sessions[sid] = record
        return record

    def list_active(self, user_id: str) -> List[Dict[str, Any]]:
        rows = [
            s.to_dict()
            for s in self._sessions.values()
            if s.user_id == user_id and not s.revoked
        ]
        rows.sort(key=lambda r: (not bool(r["is_current"]), r["last_seen_at"]), reverse=False)
        return rows

    def revoke_session(self, user_id: str, session_id: str) -> bool:
        rec = self._sessions.get(session_id)
        if not rec or rec.user_id != user_id or rec.revoked:
            return False
        rec.revoked = True
        rec.is_current = False
        return True

    def revoke_all_other_sessions(self, user_id: str, keep_session_id: str) -> int:
        revoked_count = 0
        for rec in self._sessions.values():
            if rec.user_id == user_id and rec.session_id != keep_session_id and not rec.revoked:
                rec.revoked = True
                rec.is_current = False
                revoked_count += 1
        return revoked_count

    def record_login_attempt(
        self,
        user_id: str,
        ip_address: str,
        device_label: str,
        success: bool,
        known_ips: Optional[List[str]] = None,
    ) -> LoginAttemptRecord:
        suspicious = False
        reason = ""
        if known_ips and ip_address not in known_ips:
            suspicious = True
            reason = "new_ip_address"
        elif not success:
            reason = "invalid_credentials"

        entry = LoginAttemptRecord(
            user_id=user_id.strip(),
            ip_address=ip_address.strip(),
            device_label=device_label.strip(),
            success=bool(success),
            suspicious=suspicious,
            reason=reason,
        )
        self._login_history.append(entry)
        return entry

    def get_login_history(self, user_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        rows = [
            entry.to_dict()
            for entry in reversed(self._login_history)
            if entry.user_id == user_id
        ]
        return rows[: max(1, limit)]
