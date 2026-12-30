"""
Opt-In SMS Deadline & Interview Reminders Service (#2383)
=======================================================
Provides an opt-in SMS notification channel with:
1. Configurable SMS provider (`SMS_PROVIDER`); cleanly disabled when no
   provider is configured.
2. Phone-number encryption at rest via Fernet (`enc::sms::v1::...`) and HMAC
   fingerprinting so plaintext phone numbers are never stored or logged.
3. Mandatory one-time verification code (OTP) before any reminder can be sent.
4. Customizable reminder timing (`lead_hours`) and channel toggles
   (`deadline_reminders`, `interview_reminders`).
5. Immediate unsubscribe (both web opt-out and inbound `STOP` keyword) that
   halts all outbound messages instantly.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))
        FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-fallback-secret-key-change-me")

from utils.resume_crypto import _derive_fernet_key
from utils.utc_datetime import parse_utc_timestamp, utc_now, utc_now_iso
from db.connection import open_sqlite_connection

logger = logging.getLogger(__name__)

SMS_CIPHERTEXT_PREFIX = "enc::sms::v1::"
VALID_TIMING_HOURS: Tuple[int, ...] = (1, 3, 12, 24, 48)
DEFAULT_LEAD_HOURS = 24
OTP_TTL_MINUTES = 10
MAX_OTP_ATTEMPTS = 5
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_TEN_DIGIT_IN_RE = re.compile(r"^[6-9]\d{9}$")


class SmsReminderError(Exception):
    """Raised when SMS configuration, verification, or preference input fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_provider_config() -> Dict[str, str]:
    return {
        "provider": (os.getenv("SMS_PROVIDER", "") or "").strip().lower(),
        "account_sid": (os.getenv("SMS_PROVIDER_ACCOUNT_SID", "") or "").strip(),
        "auth_token": (os.getenv("SMS_PROVIDER_AUTH_TOKEN", "") or "").strip(),
        "webhook_url": (os.getenv("SMS_PROVIDER_URL", "") or "").strip(),
        "from_number": (os.getenv("SMS_FROM_NUMBER", "") or "").strip(),
    }


def is_sms_feature_enabled(provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None) -> bool:
    """
    Returns True only when a valid SMS provider is configured (or an explicit
    provider callable is supplied). Disabled cleanly when unconfigured.
    """
    if provider_sender is not None:
        return True
    cfg = _get_provider_config()
    provider = cfg["provider"]
    if not provider or provider in ("none", "disabled", "off", "false"):
        return False
    if provider == "twilio":
        return bool(cfg["account_sid"] and cfg["auth_token"] and cfg["from_number"])
    if provider == "webhook":
        return bool(cfg["webhook_url"])
    if provider in ("stub", "console_stub", "mock", "test"):
        return True
    return False


def get_sms_provider_status(provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Returns non-secret provider readiness status for UI and diagnostics."""
    cfg = _get_provider_config()
    enabled = is_sms_feature_enabled(provider_sender=provider_sender)
    return {
        "enabled": enabled,
        "provider": "custom" if provider_sender is not None else (cfg["provider"] or "unconfigured"),
        "reason": "" if enabled else "No SMS provider is configured (set SMS_PROVIDER in environment).",
    }


def _get_sms_key_material() -> str:
    raw = (os.getenv("SMS_ENCRYPTION_KEY", "") or "").strip()
    if raw:
        return raw
    return str(getattr(Config, "FLASK_SECRET_KEY", "dev-sms-fallback-secret-key"))


def _get_fernet() -> Fernet:
    return Fernet(_derive_fernet_key(_get_sms_key_material()))


def encrypt_phone_number(e164_phone: str) -> str:
    """Encrypts a normalized phone number at rest; never stores plaintext."""
    token = _get_fernet().encrypt(e164_phone.encode("utf-8")).decode("utf-8")
    return f"{SMS_CIPHERTEXT_PREFIX}{token}"


def decrypt_phone_number(stored_value: str) -> str:
    """Decrypts an encrypted phone number from storage."""
    if not stored_value or not stored_value.startswith(SMS_CIPHERTEXT_PREFIX):
        raise SmsReminderError("Stored phone record is missing encryption envelope.", status_code=500)
    raw_token = stored_value[len(SMS_CIPHERTEXT_PREFIX):]
    try:
        return _get_fernet().decrypt(raw_token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise SmsReminderError("Unable to decrypt stored phone number with active key.", status_code=500) from exc


def compute_phone_hmac(e164_phone: str) -> str:
    """Computes a keyed HMAC-SHA256 digest for webhook STOP lookups without storing plaintext."""
    key_bytes = _get_sms_key_material().encode("utf-8")
    return hmac.new(key_bytes, e164_phone.encode("utf-8"), hashlib.sha256).hexdigest()


def normalize_phone_number(raw_phone: Any) -> str:
    """Validates and normalizes student phone input into E.164 format."""
    cleaned = re.sub(r"[\s\-().]+", "", str(raw_phone or "").strip())
    if _TEN_DIGIT_IN_RE.match(cleaned):
        cleaned = f"+91{cleaned}"
    if not _E164_RE.match(cleaned):
        raise SmsReminderError(
            "Enter a valid phone number in international format (e.g. +919876543210 or +14155551234)."
        )
    return cleaned


def mask_phone_number(e164_phone: str) -> str:
    """Returns a non-sensitive masked suffix such as `******3210` for UI and logs."""
    digits = re.sub(r"\D", "", e164_phone or "")
    tail = digits[-4:] if len(digits) >= 4 else "****"
    return f"******{tail}"


def _hash_otp(student_id: str, otp_code: str, salt: str) -> str:
    payload = f"{student_id}:{salt}:{otp_code}".encode("utf-8")
    return hmac.new(_get_sms_key_material().encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _normalize_lead_hours(raw_hours: Any) -> int:
    try:
        hours = int(raw_hours)
    except (TypeError, ValueError) as exc:
        raise SmsReminderError(
            f"Reminder timing must be one of {VALID_TIMING_HOURS} hours before."
        ) from exc
    if hours not in VALID_TIMING_HOURS:
        raise SmsReminderError(
            f"Reminder timing must be one of {VALID_TIMING_HOURS} hours before."
        )
    return hours


def _dispatch_via_configured_provider(
    e164_phone: str,
    message_body: str,
    *,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Sends an SMS through the configured provider callback, HTTP webhook, Twilio API,
    or stub without ever writing plaintext phone numbers to logs.
    """
    if provider_sender is not None:
        return provider_sender(e164_phone, message_body) or {"status": "sent", "provider": "custom"}

    cfg = _get_provider_config()
    provider = cfg["provider"]

    if provider in ("stub", "console_stub", "mock", "test"):
        logger.info("SMS stub dispatched notification via provider=%s len=%d", provider, len(message_body))
        return {"status": "sent", "provider": provider}

    if provider == "webhook":
        req = urllib.request.Request(
            cfg["webhook_url"],
            data=json.dumps({"to": e164_phone, "from": cfg["from_number"], "body": message_body}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {cfg['auth_token']}"} if cfg["auth_token"] else {}),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:  # nosec B310 - operator-configured HTTPS URL
                return {"status": "sent", "provider": "webhook", "http_status": resp.status}
        except urllib.error.URLError as exc:
            logger.warning("SMS webhook dispatch failed status=network_error")
            raise SmsReminderError("SMS delivery failed at configured webhook provider.", status_code=502) from exc

    if provider == "twilio":
        url = f"https://api.twilio.com/2010-04-01/Accounts/{cfg['account_sid']}/Messages.json"
        form_data = urllib.parse.urlencode(
            {"To": e164_phone, "From": cfg["from_number"], "Body": message_body}
        ).encode("utf-8")
        auth_pair = f"{cfg['account_sid']}:{cfg['auth_token']}".encode("utf-8")
        auth_b64 = base64.b64encode(auth_pair).decode("ascii")
        req = urllib.request.Request(
            url,
            data=form_data,
            headers={
                "Authorization": f"Basic {auth_b64}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return {"status": "sent", "provider": "twilio", "http_status": resp.status}
        except urllib.error.URLError as exc:
            logger.warning("SMS Twilio dispatch failed status=provider_error")
            raise SmsReminderError("SMS delivery failed at Twilio provider.", status_code=502) from exc

    raise SmsReminderError("No SMS provider is configured.", status_code=503)


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sms_reminder_subscriptions (
            student_id TEXT PRIMARY KEY,
            phone_encrypted TEXT NOT NULL,
            phone_hmac TEXT NOT NULL,
            masked_phone TEXT NOT NULL,
            is_verified INTEGER NOT NULL DEFAULT 0,
            opted_in INTEGER NOT NULL DEFAULT 0,
            deadline_reminders INTEGER NOT NULL DEFAULT 1,
            interview_reminders INTEGER NOT NULL DEFAULT 1,
            lead_hours INTEGER NOT NULL DEFAULT 24,
            otp_hash TEXT NOT NULL DEFAULT '',
            otp_salt TEXT NOT NULL DEFAULT '',
            otp_expires_at TEXT NOT NULL DEFAULT '',
            otp_attempts INTEGER NOT NULL DEFAULT 0,
            unsubscribed_at TEXT DEFAULT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sms_phone_hmac ON sms_reminder_subscriptions(phone_hmac)"
    )
    return conn


def _sanitize_row_for_view(
    row: Optional[sqlite3.Row],
    provider_status: Dict[str, Any],
) -> Dict[str, Any]:
    if not row:
        return {
            **provider_status,
            "configured": False,
            "masked_phone": "",
            "is_verified": False,
            "opted_in": False,
            "pending_verification": False,
            "deadline_reminders": True,
            "interview_reminders": True,
            "lead_hours": DEFAULT_LEAD_HOURS,
            "valid_timing_hours": list(VALID_TIMING_HOURS),
            "unsubscribed_at": None,
        }
    return {
        **provider_status,
        "configured": True,
        "masked_phone": row["masked_phone"],
        "is_verified": bool(row["is_verified"]),
        "opted_in": bool(row["opted_in"]),
        "pending_verification": bool(row["otp_hash"]) and not bool(row["is_verified"]),
        "deadline_reminders": bool(row["deadline_reminders"]),
        "interview_reminders": bool(row["interview_reminders"]),
        "lead_hours": int(row["lead_hours"]),
        "valid_timing_hours": list(VALID_TIMING_HOURS),
        "unsubscribed_at": row["unsubscribed_at"],
    }


def get_sms_preferences(
    student_id: str,
    *,
    db_path: Optional[str] = None,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Returns non-sensitive SMS subscription status for `student_id`."""
    owner = str(student_id or "").strip()
    provider_status = get_sms_provider_status(provider_sender=provider_sender)
    if not owner:
        return _sanitize_row_for_view(None, provider_status)

    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM sms_reminder_subscriptions WHERE student_id = ?",
            (owner,),
        ).fetchone()
    finally:
        conn.close()

    return _sanitize_row_for_view(row, provider_status)


def start_sms_verification(
    *,
    student_id: str,
    phone_number: str,
    lead_hours: int = DEFAULT_LEAD_HOURS,
    deadline_reminders: bool = True,
    interview_reminders: bool = True,
    db_path: Optional[str] = None,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
    fixed_otp_for_test: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Encrypts phone number at rest, generates a 6-digit one-time verification
    code, dispatches OTP via the configured SMS provider, and leaves `is_verified`
    and `opted_in` as False until OTP confirmation.
    """
    if not is_sms_feature_enabled(provider_sender=provider_sender):
        raise SmsReminderError(
            "SMS reminders are disabled because no SMS provider is configured.",
            status_code=503,
        )

    owner = str(student_id or "").strip()
    if not owner:
        raise SmsReminderError("Authentication required before enrolling SMS reminders.", status_code=401)

    e164 = normalize_phone_number(phone_number)
    hours = _normalize_lead_hours(lead_hours)
    masked = mask_phone_number(e164)
    phone_enc = encrypt_phone_number(e164)
    phone_digest = compute_phone_hmac(e164)

    otp_code = (
        str(fixed_otp_for_test).strip()
        if fixed_otp_for_test is not None
        else f"{secrets.randbelow(900000) + 100000}"
    )
    otp_salt = secrets.token_hex(8)
    otp_digest = _hash_otp(owner, otp_code, otp_salt)
    expires_at = (utc_now() + timedelta(minutes=OTP_TTL_MINUTES)).isoformat()
    now_iso = utc_now_iso()

    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO sms_reminder_subscriptions (
                student_id, phone_encrypted, phone_hmac, masked_phone,
                is_verified, opted_in, deadline_reminders, interview_reminders,
                lead_hours, otp_hash, otp_salt, otp_expires_at, otp_attempts,
                unsubscribed_at, updated_at
            )
            VALUES (?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, 0, NULL, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                phone_encrypted = excluded.phone_encrypted,
                phone_hmac = excluded.phone_hmac,
                masked_phone = excluded.masked_phone,
                is_verified = 0,
                opted_in = 0,
                deadline_reminders = excluded.deadline_reminders,
                interview_reminders = excluded.interview_reminders,
                lead_hours = excluded.lead_hours,
                otp_hash = excluded.otp_hash,
                otp_salt = excluded.otp_salt,
                otp_expires_at = excluded.otp_expires_at,
                otp_attempts = 0,
                unsubscribed_at = NULL,
                updated_at = excluded.updated_at
            """,
            (
                owner,
                phone_enc,
                phone_digest,
                masked,
                1 if deadline_reminders else 0,
                1 if interview_reminders else 0,
                hours,
                otp_digest,
                otp_salt,
                expires_at,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    _dispatch_via_configured_provider(
        e164,
        f"Campus Placement Agent verification code: {otp_code}. Valid for {OTP_TTL_MINUTES} minutes. Reply STOP to unsubscribe.",
        provider_sender=provider_sender,
    )
    logger.info("SMS verification code dispatched student_id=%s phone=%s", owner, masked)

    return get_sms_preferences(owner, db_path=db_path, provider_sender=provider_sender)


def verify_sms_otp(
    *,
    student_id: str,
    code: str,
    db_path: Optional[str] = None,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Verifies one-time code and activates opt-in SMS delivery for the student."""
    if not is_sms_feature_enabled(provider_sender=provider_sender):
        raise SmsReminderError(
            "SMS reminders are disabled because no SMS provider is configured.",
            status_code=503,
        )

    owner = str(student_id or "").strip()
    clean_code = re.sub(r"\s+", "", str(code or ""))
    if not re.fullmatch(r"\d{6}", clean_code):
        raise SmsReminderError("Verification code must be a 6-digit number.")

    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM sms_reminder_subscriptions WHERE student_id = ?",
            (owner,),
        ).fetchone()
        if not row or not row["otp_hash"]:
            raise SmsReminderError("No pending phone verification found. Request a new code first.")

        attempts = int(row["otp_attempts"] or 0)
        if attempts >= MAX_OTP_ATTEMPTS:
            raise SmsReminderError("Too many incorrect verification attempts. Request a new code.", status_code=429)

        expires_dt = parse_utc_timestamp(row["otp_expires_at"])
        if expires_dt and utc_now() > expires_dt:
            raise SmsReminderError("Verification code expired. Please request a new code.")

        expected_hash = row["otp_hash"]
        actual_hash = _hash_otp(owner, clean_code, row["otp_salt"])
        if not hmac.compare_digest(expected_hash, actual_hash):
            conn.execute(
                "UPDATE sms_reminder_subscriptions SET otp_attempts = otp_attempts + 1, updated_at = ? WHERE student_id = ?",
                (utc_now_iso(), owner),
            )
            conn.commit()
            raise SmsReminderError("Incorrect verification code.")

        conn.execute(
            """
            UPDATE sms_reminder_subscriptions
            SET is_verified = 1, opted_in = 1, otp_hash = '', otp_salt = '',
                otp_expires_at = '', otp_attempts = 0, unsubscribed_at = NULL, updated_at = ?
            WHERE student_id = ?
            """,
            (utc_now_iso(), owner),
        )
        conn.commit()
        logger.info("SMS phone verified and opted in student_id=%s phone=%s", owner, row["masked_phone"])
    finally:
        conn.close()

    return get_sms_preferences(owner, db_path=db_path, provider_sender=provider_sender)


def update_sms_timing_preferences(
    *,
    student_id: str,
    lead_hours: int,
    deadline_reminders: Optional[bool] = None,
    interview_reminders: Optional[bool] = None,
    db_path: Optional[str] = None,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Updates reminder lead time and notification types for an enrolled student."""
    if not is_sms_feature_enabled(provider_sender=provider_sender):
        raise SmsReminderError(
            "SMS reminders are disabled because no SMS provider is configured.",
            status_code=503,
        )

    owner = str(student_id or "").strip()
    hours = _normalize_lead_hours(lead_hours)

    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM sms_reminder_subscriptions WHERE student_id = ?",
            (owner,),
        ).fetchone()
        if not row or not bool(row["is_verified"]):
            raise SmsReminderError("Verify a phone number before updating SMS reminder timing.")

        next_deadline = int(row["deadline_reminders"]) if deadline_reminders is None else (1 if deadline_reminders else 0)
        next_interview = int(row["interview_reminders"]) if interview_reminders is None else (1 if interview_reminders else 0)

        conn.execute(
            """
            UPDATE sms_reminder_subscriptions
            SET lead_hours = ?, deadline_reminders = ?, interview_reminders = ?, updated_at = ?
            WHERE student_id = ?
            """,
            (hours, next_deadline, next_interview, utc_now_iso(), owner),
        )
        conn.commit()
    finally:
        conn.close()

    return get_sms_preferences(owner, db_path=db_path, provider_sender=provider_sender)


def unsubscribe_sms(
    *,
    student_id: str,
    db_path: Optional[str] = None,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Immediately stops SMS reminders for `student_id`."""
    owner = str(student_id or "").strip()
    now_iso = utc_now_iso()
    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT masked_phone FROM sms_reminder_subscriptions WHERE student_id = ?",
            (owner,),
        ).fetchone()
        if row:
            conn.execute(
                """
                UPDATE sms_reminder_subscriptions
                SET opted_in = 0, otp_hash = '', otp_salt = '',
                    unsubscribed_at = ?, updated_at = ?
                WHERE student_id = ?
                """,
                (now_iso, now_iso, owner),
            )
            conn.commit()
            logger.info("Student unsubscribed from SMS reminders student_id=%s phone=%s", owner, row["masked_phone"])
    finally:
        conn.close()

    return get_sms_preferences(owner, db_path=db_path, provider_sender=provider_sender)


def handle_inbound_sms_stop(
    *,
    from_phone: str,
    body: str,
    db_path: Optional[str] = None,
) -> bool:
    """Processes carrier `STOP` / `UNSUBSCRIBE` webhook immediately via HMAC lookup."""
    cmd = re.sub(r"\s+", "", str(body or "").strip()).upper()
    if cmd not in ("STOP", "UNSUBSCRIBE", "CANCEL", "QUIT", "END"):
        return False

    e164 = normalize_phone_number(from_phone)
    phone_digest = compute_phone_hmac(e164)
    now_iso = utc_now_iso()

    conn = _get_db_connection(db_path=db_path)
    try:
        cur = conn.execute(
            """
            UPDATE sms_reminder_subscriptions
            SET opted_in = 0, unsubscribed_at = ?, updated_at = ?
            WHERE phone_hmac = ?
            """,
            (now_iso, now_iso, phone_digest),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def send_sms_reminder(
    *,
    student_id: str,
    reminder_type: str,
    message_text: str,
    category: Optional[str] = None,
    now_dt: Optional[Any] = None,
    db_path: Optional[str] = None,
    provider_sender: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Dispatches a deadline or interview SMS reminder ONLY when:
      1. A provider is configured (`is_sms_feature_enabled()`),
      2. The student's phone number is verified (`is_verified=True`),
      3. The student is currently opted in and not unsubscribed (`opted_in=True`),
      4. The requested `reminder_type` ('deadline' | 'interview') and category preference
         are enabled and the student is outside quiet hours in their timezone.
    Never logs the plaintext phone number.
    """
    if not is_sms_feature_enabled(provider_sender=provider_sender):
        return {"sent": False, "reason": "sms_provider_not_configured"}

    rtype = str(reminder_type or "deadline").strip().lower()
    if rtype not in ("deadline", "interview"):
        raise SmsReminderError("reminder_type must be 'deadline' or 'interview'.")

    owner = str(student_id or "").strip()
    policy_category = category or ("deadlines" if rtype == "deadline" else "interview_reminders")

    try:
        from utils.notification_policy_service import evaluate_notification_delivery

        decision = evaluate_notification_delivery(
            owner,
            category=policy_category,
            channel="sms",
            now_dt=now_dt,
            defer_payload={"reminder_type": rtype, "message_text": str(message_text or "")},
            db_path=db_path,
        )
        if not decision["allowed"]:
            return {
                "sent": False,
                "reason": decision["reason"],
                "action": decision["action"],
                "deferred_id": decision.get("deferred_id"),
                "deliver_after_utc": decision.get("deliver_after_utc"),
            }
    except Exception as policy_err:
        logger.warning("SMS notification policy fallback warning for %s: %s", owner, policy_err)

    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM sms_reminder_subscriptions WHERE student_id = ?",
            (owner,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return {"sent": False, "reason": "no_subscription"}
    if not bool(row["is_verified"]):
        return {"sent": False, "reason": "phone_not_verified"}
    if not bool(row["opted_in"]) or row["unsubscribed_at"] is not None:
        return {"sent": False, "reason": "unsubscribed"}
    if rtype == "deadline" and not bool(row["deadline_reminders"]):
        return {"sent": False, "reason": "deadline_reminders_disabled"}
    if rtype == "interview" and not bool(row["interview_reminders"]):
        return {"sent": False, "reason": "interview_reminders_disabled"}

    e164_phone = decrypt_phone_number(row["phone_encrypted"])
    body = f"{str(message_text or '').strip()} Reply STOP to opt out."
    dispatch_res = _dispatch_via_configured_provider(
        e164_phone,
        body,
        provider_sender=provider_sender,
    )
    logger.info(
        "SMS reminder dispatched student_id=%s type=%s phone=%s provider=%s",
        owner,
        rtype,
        row["masked_phone"],
        dispatch_res.get("provider", "configured"),
    )
    return {
        "sent": True,
        "reminder_type": rtype,
        "masked_phone": row["masked_phone"],
        "provider": dispatch_res.get("provider", "configured"),
    }
