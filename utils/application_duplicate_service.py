"""
Duplicate Job/Internship Application Detection Service.
=======================================================
Provides deterministic, privacy-scoped duplicate detection and server-validated
confirmation tokens for student job/internship applications.

Rules:
- Evaluates three normalized primary fields: company name, role title, and
  application date. Never flags a duplicate on company name alone.
- Match levels:
  - ``high``: normalized company, role, AND valid calendar application date match.
  - ``possible``: normalized company and role match, but at least one date is
    missing or cannot be reliably parsed/compared.
  - None: different company, meaningfully different role, or two valid
    calendar dates that differ.
- Never modifies, merges, or deletes existing records.
- Strictly scoped to the authenticated student's own records.
- Uses stateless HMAC-SHA256 confirmation tokens bound to
  ``(student_id, norm_company, norm_role, norm_date)`` with a TTL and
  in-process single-use nonce tracking to prevent blind client bypasses and
  accidental repeated confirmations.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from db.connection import get_connection, get_table_columns
from utils.application_csv_import_service import normalize_import_date

logger = logging.getLogger(__name__)

DEFAULT_CONFIRMATION_TTL_SECONDS = 600
MAX_CANDIDATE_ROWS = 200
MAX_RETURNED_MATCHES = 5
MAX_CONSUMED_NONCES = 10000

_HARMLESS_PUNCT_RE = re.compile(r"""[.,;:'"`()\[\]{}_\-–—/\\|]+""")
_WHITESPACE_RE = re.compile(r"\s+")
_ALNUM_TOKEN_RE = re.compile(r"[a-z0-9]+")

_NONCE_LOCK = threading.Lock()
_CONSUMED_NONCES: Dict[str, float] = {}


def normalize_company_name(value: Optional[str]) -> str:
    """Normalize company name for deterministic, safe equivalence checks.

    Trims whitespace, applies NFKC Unicode normalization, lowercases, replaces
    harmless punctuation with spaces, and collapses repeated spaces while
    preserving distinguishing alphanumeric characters and symbols like ``+``,
    ``#``, and ``&``.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    if not text:
        return ""
    text = _HARMLESS_PUNCT_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def normalize_role_title(value: Optional[str]) -> str:
    """Normalize role title while preserving meaningful distinctions.

    Trims whitespace, lowercases, removes harmless separator punctuation, and
    collapses spaces. Preserves terms like ``frontend`` vs ``backend``,
    ``intern`` vs ``engineer``, and symbols like ``c++`` / ``c#``.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    if not text:
        return ""
    text = _HARMLESS_PUNCT_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def parse_application_date(value: Optional[str]) -> Tuple[Optional[str], bool]:
    """Parse an application date into canonical ``YYYY-MM-DD``.

    Returns ``(canonical_date, is_invalid_non_empty)``.
    - Blank/missing input returns ``(None, False)``.
    - Valid supported date format returns ``("YYYY-MM-DD", False)``.
    - Non-empty unparseable/invalid date returns ``(None, True)``.
    """
    raw = str(value or "").strip()
    if not raw:
        return None, False
    try:
        canonical, _ = normalize_import_date(raw)
        if not canonical:
            return None, False
        parsed = datetime.strptime(canonical, "%Y-%m-%d")
        return parsed.strftime("%Y-%m-%d"), False
    except (ValueError, TypeError):
        return None, True


def normalize_application_date(value: Optional[str]) -> Optional[str]:
    """Return canonical ``YYYY-MM-DD`` calendar date, or ``None`` if missing/invalid."""
    canonical, _ = parse_application_date(value)
    return canonical


def _escape_like(text: str) -> str:
    """Escape SQL LIKE wildcards using backslash as the escape character."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _select_company_anchor_token(norm_company: str) -> str:
    """Pick the longest alphanumeric token (>=2 chars) to prefilter SQL candidates."""
    tokens = [tok for tok in _ALNUM_TOKEN_RE.findall(norm_company) if len(tok) >= 2]
    if not tokens:
        return ""
    return max(tokens, key=len)


def _fetch_candidate_applications(
    student_id: str,
    norm_company: str,
    *,
    exclude_app_id: Optional[str] = None,
    db_path: Optional[str] = None,
    max_candidates: int = MAX_CANDIDATE_ROWS,
) -> List[Dict[str, Any]]:
    """Query a bounded, student-scoped subset of ``job_applications`` rows."""
    anchor = _select_company_anchor_token(norm_company)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        conditions = ["student_id = ?"]
        params: List[Any] = [student_id]

        cols = set(get_table_columns(cursor, "job_applications"))
        if "archived_at" in cols:
            conditions.append("archived_at IS NULL")

        if exclude_app_id:
            conditions.append("id != ?")
            params.append(str(exclude_app_id).strip())

        if anchor:
            conditions.append("LOWER(company_name) LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(anchor)}%")
        else:
            conditions.append("LOWER(TRIM(company_name)) = ?")
            params.append(norm_company)

        params.append(max(1, min(int(max_candidates), 1000)))
        sql = (
            "SELECT id, company_name, role_title, status, application_date "
            "FROM job_applications "
            "WHERE " + " AND ".join(conditions) + " "
            "ORDER BY application_date DESC, created_at DESC "
            "LIMIT ?"
        )
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


def classify_application_match(
    candidate_company: str,
    candidate_role: str,
    candidate_date_norm: Optional[str],
    existing_row: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Compare one normalized candidate against one existing student record.

    Returns a sanitized match descriptor dict, or ``None`` if not a duplicate.
    """
    existing_company_norm = normalize_company_name(existing_row.get("company_name"))
    existing_role_norm = normalize_role_title(existing_row.get("role_title"))

    if (
        not candidate_company
        or not candidate_role
        or existing_company_norm != candidate_company
        or existing_role_norm != candidate_role
    ):
        return None

    existing_date_raw = existing_row.get("application_date")
    existing_date_norm, existing_date_invalid = parse_application_date(existing_date_raw)

    if candidate_date_norm and existing_date_norm:
        if candidate_date_norm != existing_date_norm:
            return None
        match_level = "high"
        matched_fields = ["company", "role", "application_date"]
        reason = "Company, role, and application date match an existing application."
    else:
        match_level = "possible"
        matched_fields = ["company", "role"]
        if not candidate_date_norm and not existing_date_norm:
            reason = (
                "Company and role match an existing application, "
                "but application dates are unavailable for comparison."
            )
        elif existing_date_invalid or not existing_date_norm:
            reason = (
                "Company and role match an existing application, "
                "but the existing application date could not be reliably compared."
            )
        else:
            reason = (
                "Company and role match an existing application, "
                "but the new application date is missing or could not be reliably compared."
            )

    return {
        "id": str(existing_row.get("id") or ""),
        "company": str(existing_row.get("company_name") or "").strip(),
        "role": str(existing_row.get("role_title") or "").strip(),
        "application_date": existing_date_norm or (str(existing_date_raw).strip() if existing_date_raw else None),
        "status": str(existing_row.get("status") or "Applied").strip() or "Applied",
        "match_level": match_level,
        "matched_fields": matched_fields,
        "reason": reason,
    }


def find_possible_duplicate_applications(
    student_id: str,
    company_name: str,
    role_title: str,
    application_date: Optional[str] = None,
    *,
    exclude_app_id: Optional[str] = None,
    db_path: Optional[str] = None,
    max_candidates: int = MAX_CANDIDATE_ROWS,
    max_matches: int = MAX_RETURNED_MATCHES,
) -> Dict[str, Any]:
    """Check whether a candidate application resembles any existing record for ``student_id``."""
    clean_student_id = str(student_id or "").strip()
    norm_company = normalize_company_name(company_name)
    norm_role = normalize_role_title(role_title)
    norm_date, date_invalid = parse_application_date(application_date)

    if not clean_student_id or not norm_company or not norm_role:
        return {
            "has_duplicate": False,
            "match_level": None,
            "matched_fields": [],
            "matches": [],
            "normalized": {
                "company": norm_company,
                "role": norm_role,
                "application_date": norm_date,
                "date_invalid": date_invalid,
            },
        }

    candidates = _fetch_candidate_applications(
        clean_student_id,
        norm_company,
        exclude_app_id=exclude_app_id,
        db_path=db_path,
        max_candidates=max_candidates,
    )

    matches: List[Dict[str, Any]] = []
    for row in candidates:
        match = classify_application_match(norm_company, norm_role, norm_date, row)
        if match is not None:
            matches.append(match)

    # Prioritize high-confidence matches ahead of possible matches.
    matches.sort(key=lambda item: (0 if item["match_level"] == "high" else 1))
    limited_matches = matches[: max(1, int(max_matches))]

    if not limited_matches:
        return {
            "has_duplicate": False,
            "match_level": None,
            "matched_fields": [],
            "matches": [],
            "normalized": {
                "company": norm_company,
                "role": norm_role,
                "application_date": norm_date,
                "date_invalid": date_invalid,
            },
        }

    primary = limited_matches[0]
    return {
        "has_duplicate": True,
        "match_level": primary["match_level"],
        "matched_fields": primary["matched_fields"],
        "matches": limited_matches,
        "normalized": {
            "company": norm_company,
            "role": norm_role,
            "application_date": norm_date,
            "date_invalid": date_invalid,
        },
    }


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def _evict_expired_nonces(now: float) -> None:
    expired = [nonce for nonce, exp in _CONSUMED_NONCES.items() if exp <= now]
    for nonce in expired:
        _CONSUMED_NONCES.pop(nonce, None)
    if len(_CONSUMED_NONCES) > MAX_CONSUMED_NONCES:
        oldest = sorted(_CONSUMED_NONCES.items(), key=lambda item: item[1])
        for nonce, _ in oldest[: len(_CONSUMED_NONCES) - MAX_CONSUMED_NONCES]:
            _CONSUMED_NONCES.pop(nonce, None)


def clear_consumed_confirmation_nonces() -> None:
    """Clear consumed confirmation nonces (intended for isolated test cleanup)."""
    with _NONCE_LOCK:
        _CONSUMED_NONCES.clear()


def issue_duplicate_confirmation_token(
    *,
    student_id: str,
    company_name: str,
    role_title: str,
    application_date: Optional[str],
    matched_ids: List[str],
    secret_key: str,
    ttl_seconds: int = DEFAULT_CONFIRMATION_TTL_SECONDS,
    now: Optional[float] = None,
) -> str:
    """Issue a short-lived HMAC-SHA256 confirmation token bound to student and fields."""
    if not secret_key:
        raise ValueError("A non-empty secret_key is required to sign confirmation tokens.")

    current_ts = int(now if now is not None else time.time())
    ttl = max(30, int(ttl_seconds))
    norm_company = normalize_company_name(company_name)
    norm_role = normalize_role_title(role_title)
    norm_date = normalize_application_date(application_date) or ""

    payload = {
        "v": 1,
        "s": str(student_id).strip(),
        "c": norm_company,
        "r": norm_role,
        "d": norm_date,
        "m": sorted(str(mid) for mid in matched_ids if mid)[:MAX_RETURNED_MATCHES],
        "iat": current_ts,
        "exp": current_ts + ttl,
        "n": secrets.token_urlsafe(12),
    }
    encoded_payload = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        str(secret_key).encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_payload}.{_b64url_encode(signature)}"


def _decode_signed_token_payload(
    token: str,
    secret_key: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Decode and HMAC-verify a confirmation token without checking claims."""
    raw_token = str(token or "").strip()
    parts = raw_token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None, "malformed"

    encoded_payload, encoded_sig = parts
    expected_sig = hmac.new(
        str(secret_key).encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        supplied_sig = _b64url_decode(encoded_sig)
    except Exception:
        return None, "malformed"

    if not hmac.compare_digest(supplied_sig, expected_sig):
        return None, "invalid_signature"

    try:
        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
    except Exception:
        return None, "malformed"

    if not isinstance(payload, dict) or payload.get("v") != 1:
        return None, "malformed"

    return payload, None


def verify_duplicate_confirmation_token(
    token: str,
    *,
    student_id: str,
    company_name: str,
    role_title: str,
    application_date: Optional[str],
    secret_key: str,
    consume: bool = True,
    now: Optional[float] = None,
) -> Tuple[bool, Optional[str]]:
    """Verify a server-issued duplicate confirmation token.

    Returns ``(is_valid, error_code)`` where ``error_code`` is one of:
    - ``None`` (valid)
    - ``"missing_secret"``
    - ``"malformed"``
    - ``"invalid_signature"``
    - ``"expired"``
    - ``"student_mismatch"``
    - ``"payload_mismatch"``
    - ``"already_used"``
    """
    if not secret_key:
        return False, "missing_secret"

    payload, decode_err = _decode_signed_token_payload(token, secret_key)
    if decode_err or payload is None:
        return False, decode_err or "malformed"

    current_ts = float(now if now is not None else time.time())
    try:
        exp = float(payload["exp"])
    except (KeyError, TypeError, ValueError):
        return False, "malformed"

    if current_ts > exp:
        return False, "expired"

    if str(payload.get("s") or "") != str(student_id or "").strip():
        return False, "student_mismatch"

    if (
        payload.get("c") != normalize_company_name(company_name)
        or payload.get("r") != normalize_role_title(role_title)
        or payload.get("d") != (normalize_application_date(application_date) or "")
    ):
        return False, "payload_mismatch"

    nonce = str(payload.get("n") or "").strip()
    if not nonce:
        return False, "malformed"

    if consume:
        with _NONCE_LOCK:
            _evict_expired_nonces(current_ts)
            if nonce in _CONSUMED_NONCES:
                return False, "already_used"
            _CONSUMED_NONCES[nonce] = exp

    return True, None


def confirmation_error_message(error_code: Optional[str]) -> Tuple[str, int]:
    """Map verification error code to a safe user-facing message and HTTP status."""
    messages = {
        "expired": ("Duplicate confirmation expired. Please review and submit again.", 400),
        "payload_mismatch": (
            "Application details changed after the duplicate warning. Please review and confirm again.",
            400,
        ),
        "already_used": (
            "This duplicate confirmation was already submitted. No extra application was created.",
            409,
        ),
        "student_mismatch": ("This confirmation token is not valid for your account.", 403),
    }
    return messages.get(
        error_code or "",
        ("Invalid duplicate confirmation token. Please review the application and submit again.", 400),
    )


def build_duplicate_warning_payload(
    *,
    detection: Dict[str, Any],
    company_name: str,
    role_title: str,
    application_date: Optional[str],
    confirmation_token: str,
) -> Dict[str, Any]:
    """Build the structured duplicate warning JSON response for clients."""
    matches = detection["matches"]
    primary = matches[0]
    match_level = detection["match_level"]
    matched_fields = detection["matched_fields"]
    norm = detection["normalized"]

    if match_level == "high":
        message = (
            "A very similar application already exists with the same company, role, and application date."
        )
    else:
        message = (
            "A similar application already exists with the same company and role. "
            "The application date could not be reliably compared."
        )

    date_note = None
    if norm.get("date_invalid"):
        date_note = "The entered application date could not be parsed as a valid calendar date."
    elif match_level == "possible":
        date_note = primary.get("reason")

    raw_date = str(application_date or "").strip() or None
    return {
        "success": False,
        "possible_duplicate": True,
        "duplicate": True,
        "requires_confirmation": True,
        "match_level": match_level,
        "matched_fields": matched_fields,
        "existing_application": primary,
        "existing_applications": matches,
        "application_id": primary.get("id"),
        "reason": primary.get("reason"),
        "new_application": {
            "company": str(company_name or "").strip(),
            "role": str(role_title or "").strip(),
            "application_date": norm.get("application_date") or raw_date,
        },
        "date_comparison_note": date_note,
        "confirmation_token": confirmation_token,
        "message": message,
        "error": message,
    }


def evaluate_application_duplicate_gate(
    *,
    student_id: str,
    company_name: str,
    role_title: str,
    application_date: Optional[str],
    confirmation_token: Optional[str],
    secret_key: str,
    exclude_app_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Single-entry gate for application-creation routes.

    Returns a dictionary describing the action to take:
    - ``{"action": "allow", "canonical_date": Optional[str], "confirmed_duplicate": bool}``
    - ``{"action": "warn", "status_code": 409, "payload": dict}``
    - ``{"action": "reject", "status_code": int, "message": str}``
    """
    raw_token = str(confirmation_token or "").strip()
    canonical_date = normalize_application_date(application_date)

    if raw_token:
        is_valid, err_code = verify_duplicate_confirmation_token(
            raw_token,
            student_id=student_id,
            company_name=company_name,
            role_title=role_title,
            application_date=application_date,
            secret_key=secret_key,
            consume=True,
        )
        if not is_valid:
            msg, status_code = confirmation_error_message(err_code)
            return {"action": "reject", "status_code": status_code, "message": msg, "error_code": err_code}
        return {"action": "allow", "canonical_date": canonical_date, "confirmed_duplicate": True}

    detection = find_possible_duplicate_applications(
        student_id=student_id,
        company_name=company_name,
        role_title=role_title,
        application_date=application_date,
        exclude_app_id=exclude_app_id,
        db_path=db_path,
    )
    if not detection["has_duplicate"]:
        return {"action": "allow", "canonical_date": canonical_date, "confirmed_duplicate": False}

    token = issue_duplicate_confirmation_token(
        student_id=student_id,
        company_name=company_name,
        role_title=role_title,
        application_date=application_date,
        matched_ids=[m["id"] for m in detection["matches"]],
        secret_key=secret_key,
    )
    payload = build_duplicate_warning_payload(
        detection=detection,
        company_name=company_name,
        role_title=role_title,
        application_date=application_date,
        confirmation_token=token,
    )
    return {"action": "warn", "status_code": 409, "payload": payload}
