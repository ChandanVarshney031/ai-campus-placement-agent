"""Standardized API error response builder and unified HTTP normalizer (#3408).

Ensures all API/JSON routes and global Flask error handlers return one
documented JSON envelope with:
- ``success``: ``False``
- ``code``: stable machine-readable error code (e.g. ``validation_error``)
- ``message``: safe human-readable error message
- ``field_errors`` (optional): ``{field: message}`` validation mapping
- ``error``: backward-compatible string message/label for legacy callers
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple


STATUS_DEFAULT_CODES: Dict[int, str] = {
    400: "validation_error",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limit_exceeded",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    504: "gateway_timeout",
}

STATUS_DEFAULT_MESSAGES: Dict[int, str] = {
    400: "Invalid request parameters. Please check your input and try again.",
    401: "Authentication required.",
    403: "You do not have permission to perform this action.",
    404: "The requested resource could not be found.",
    405: "The HTTP method is not allowed for this endpoint.",
    409: "The request conflicts with the current state of the resource.",
    413: "The uploaded payload exceeds the maximum allowed size.",
    422: "Some submitted fields are invalid. Please review your input and try again.",
    429: "Too many requests. Please wait before trying again.",
    500: "An unexpected internal server error occurred. Please try again later.",
    502: "Upstream service error. Please try again later.",
    503: "Service temporarily unavailable. Please try again shortly.",
    504: "The request timed out. Please try again.",
}

_MACHINE_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$|^[A-Z][A-Z0-9_]{2,63}$")
_HTML_LIKE_RE = re.compile(r"^\s*(?:<!doctype\s+html|<html|<head|<body|<title|<div|<p\b)", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_LEAK_RE = re.compile(
    r"(?:Traceback \(most recent call last\)|File \"[^\"]+\", line \d+|sqlalchemy\.|sqlite3\.OperationalError)",
    re.IGNORECASE,
)


def default_code_for_status(status_code: int) -> str:
    """Return the canonical machine-readable error code for an HTTP status."""
    code = STATUS_DEFAULT_CODES.get(int(status_code))
    if code:
        return code
    if 400 <= int(status_code) < 500:
        return "bad_request"
    return "internal_error"


def default_message_for_status(status_code: int) -> str:
    """Return a safe human-readable default message for an HTTP status."""
    msg = STATUS_DEFAULT_MESSAGES.get(int(status_code))
    if msg:
        return msg
    if 400 <= int(status_code) < 500:
        return "The request could not be processed."
    return STATUS_DEFAULT_MESSAGES[500]


def is_json_error_request(req: Any) -> bool:
    """Return True when the incoming Flask/Werkzeug request expects JSON errors."""
    if req is None:
        return False
    path = getattr(req, "path", "") or ""
    if path.startswith("/api/"):
        return True
    if bool(getattr(req, "is_json", False)):
        return True
    args = getattr(req, "args", None)
    if args is not None and str(args.get("async", "")).lower() == "true":
        return True
    headers = getattr(req, "headers", None)
    if headers is not None:
        accept = str(headers.get("Accept", "") or "").lower()
        if "application/json" in accept:
            return True
        if str(headers.get("X-Requested-With", "") or "") == "XMLHttpRequest":
            return True
    return False


def normalize_field_errors(raw_errors: Any) -> Optional[Dict[str, str]]:
    """Normalize dict/list field error structures into ``{field: message}``."""
    if not raw_errors:
        return None
    normalized: Dict[str, str] = {}

    if isinstance(raw_errors, Mapping):
        for raw_key, raw_val in raw_errors.items():
            key = str(raw_key or "").strip()
            if not key:
                continue
            if isinstance(raw_val, (list, tuple)):
                joined = "; ".join(str(v).strip() for v in raw_val if str(v or "").strip())
                if joined:
                    normalized[key] = joined
            else:
                val = str(raw_val or "").strip()
                if val:
                    normalized[key] = val
    elif isinstance(raw_errors, (list, tuple)):
        for item in raw_errors:
            if isinstance(item, Mapping):
                loc = item.get("field") or item.get("name") or item.get("loc")
                if isinstance(loc, (list, tuple)):
                    loc = ".".join(str(part) for part in loc if str(part) not in ("body", "query", ""))
                msg = str(item.get("message") or item.get("msg") or "").strip()
                key = str(loc or "").strip()
                if key and msg:
                    normalized[key] = msg

    return normalized or None


def sanitize_error_message(raw_message: Any, status_code: int = 400) -> str:
    """Ensure an error message is safe, plain text, and non-empty."""
    default_msg = default_message_for_status(status_code)
    if raw_message is None:
        return default_msg
    text = str(raw_message).strip()
    if not text:
        return default_msg
    if _HTML_LIKE_RE.match(text):
        return default_msg
    if int(status_code) >= 500 and _LEAK_RE.search(text):
        return default_msg
    cleaned = _HTML_TAG_RE.sub(" ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return default_msg
    if len(cleaned) > 1000:
        cleaned = cleaned[:997].rstrip() + "..."
    return cleaned


def build_json_error_payload(
    code: Optional[str] = None,
    message: Optional[str] = None,
    status_code: int = 400,
    field_errors: Any = None,
    error_label: Optional[str] = None,
    request_id: Optional[str] = None,
    reference_id: Optional[str] = None,
    extra: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Build the canonical unified JSON error payload (#3408)."""
    resolved_status = int(status_code or 400)
    raw_code = str(code or "").strip()
    resolved_code = raw_code or default_code_for_status(resolved_status)
    resolved_message = sanitize_error_message(message, status_code=resolved_status)
    resolved_error_str = str(error_label).strip() if error_label is not None and str(error_label).strip() else resolved_message

    payload: Dict[str, Any] = {
        "success": False,
        "code": resolved_code,
        "message": resolved_message,
        "error": resolved_error_str,
    }

    normalized_fields = normalize_field_errors(field_errors)
    if normalized_fields:
        payload["field_errors"] = normalized_fields

    if request_id:
        payload["request_id"] = str(request_id)
    if reference_id:
        payload["reference_id"] = str(reference_id)

    if extra:
        for key, value in extra.items():
            if key in ("success", "code", "message", "error", "field_errors", "traceback", "stacktrace"):
                continue
            if value is not None or key not in payload:
                payload[key] = value

    return payload


def normalize_error_payload(
    raw_body: Any,
    status_code: int = 400,
    default_code: Optional[str] = None,
    request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Normalize heterogeneous blueprint error payloads/strings into canonical shape."""
    resolved_status = int(status_code or 400)

    if isinstance(raw_body, Mapping):
        data = dict(raw_body)
        err_val = data.get("error")
        nested_err = err_val if isinstance(err_val, Mapping) else {}
        legacy_error_str = err_val.strip() if isinstance(err_val, str) and err_val.strip() else None

        raw_code = data.get("code") or data.get("error_code") or nested_err.get("code")
        if not raw_code and legacy_error_str and _MACHINE_CODE_RE.match(legacy_error_str):
            raw_code = legacy_error_str
        if not raw_code and isinstance(data.get("status"), str) and data["status"] == "not_found":
            raw_code = "not_found"
        if not raw_code:
            raw_code = default_code

        raw_message = (
            data.get("message")
            or nested_err.get("message")
            or data.get("error_description")
            or data.get("detail")
            or data.get("msg")
            or data.get("description")
        )
        if not raw_message and isinstance(err_val, str):
            raw_message = err_val if not _MACHINE_CODE_RE.match(err_val.strip()) else default_message_for_status(resolved_status)
        if isinstance(raw_message, (list, tuple)):
            # Handle FastAPI/Pydantic-style list of detail dicts
            extracted_msgs = [
                str(item.get("msg") or item.get("message") or item).strip()
                for item in raw_message
                if item
            ]
            raw_message = "; ".join(m for m in extracted_msgs if m) or None

        raw_fields = (
            data.get("field_errors")
            or nested_err.get("field_errors")
            or data.get("errors")
            or (data.get("detail") if isinstance(data.get("detail"), list) else None)
        )
        for details_candidate, msg_fallback in (
            (nested_err.get("details"), raw_message),
            (data.get("details"), raw_message),
        ):
            if not raw_fields and isinstance(details_candidate, Mapping):
                if isinstance(details_candidate.get("fields"), Mapping):
                    raw_fields = details_candidate["fields"]
                elif details_candidate.get("field") and (details_candidate.get("message") or msg_fallback):
                    raw_fields = {
                        str(details_candidate["field"]): str(details_candidate.get("message") or msg_fallback)
                    }
        if not raw_fields and data.get("field") and raw_message:
            raw_fields = {str(data["field"]): str(raw_message)}

        req_id = data.get("request_id") or nested_err.get("request_id") or request_id
        ref_id = data.get("reference_id")
        return build_json_error_payload(
            code=raw_code,
            message=raw_message,
            status_code=resolved_status,
            field_errors=raw_fields,
            error_label=legacy_error_str,
            request_id=req_id,
            reference_id=ref_id,
            extra=data,
        )

    if isinstance(raw_body, (bytes, bytearray)):
        raw_body = raw_body.decode("utf-8", errors="replace")

    return build_json_error_payload(
        code=default_code,
        message=raw_body if isinstance(raw_body, str) else None,
        status_code=resolved_status,
        request_id=request_id,
    )


def make_json_error_response(
    code: Optional[str] = None,
    message: Optional[str] = None,
    status_code: int = 400,
    field_errors: Any = None,
    error_label: Optional[str] = None,
    request_id: Optional[str] = None,
    reference_id: Optional[str] = None,
    extra: Optional[Mapping[str, Any]] = None,
    headers: Optional[Mapping[str, str]] = None,
):
    """Build a Flask JSON Response using the unified error envelope."""
    from flask import jsonify

    payload = build_json_error_payload(
        code=code,
        message=message,
        status_code=status_code,
        field_errors=field_errors,
        error_label=error_label,
        request_id=request_id,
        reference_id=reference_id,
        extra=extra,
    )
    resp = jsonify(payload)
    resp.status_code = int(status_code)
    if headers:
        for k, v in headers.items():
            resp.headers[k] = v
    return resp


def normalize_json_error_response(response: Any, req: Any = None, request_id: Optional[str] = None) -> Any:
    """Ensure any 4xx/5xx JSON (or JSON-requested) response follows the unified envelope."""
    if response is None:
        return response
    status_code = int(getattr(response, "status_code", 200) or 200)
    if status_code < 400 or getattr(response, "direct_passthrough", False):
        return response

    mimetype = str(getattr(response, "mimetype", "") or "").lower()
    is_json_body = mimetype == "application/json" or mimetype.endswith("+json")
    should_convert_plain = (not is_json_body) and is_json_error_request(req) and mimetype in (
        "text/plain",
        "text/html",
        "",
    )
    if not is_json_body and not should_convert_plain:
        return response

    raw_text = response.get_data(as_text=True) or ""
    parsed: Any = raw_text
    if is_json_body and raw_text.strip():
        try:
            parsed = json.loads(raw_text)
        except (ValueError, TypeError):
            parsed = raw_text

    normalized = normalize_error_payload(parsed, status_code=status_code, request_id=request_id)
    response.set_data(json.dumps(normalized))
    response.mimetype = "application/json"
    return response


def build_api_error(
    code: str,
    message: str,
    http_status: int = 400,
    details: Optional[Dict[str, Any]] = None,
    request_id: Optional[str] = None,
) -> Tuple[Dict[str, Any], int]:
    """Build a standardized (payload, http_status) tuple for API error responses."""
    error_obj: Dict[str, Any] = {
        "code": str(code).strip() or "unknown_error",
        "message": str(message).strip() or "An error occurred.",
        "status": int(http_status),
    }
    if details:
        error_obj["details"] = dict(details)
    if request_id:
        error_obj["request_id"] = str(request_id)

    return {"ok": False, "error": error_obj}, int(http_status)


def validation_error(message: str, field: Optional[str] = None) -> Tuple[Dict[str, Any], int]:
    """Return a standardized 400 validation error."""
    details = {"field": field} if field else None
    return build_api_error("validation_error", message, http_status=400, details=details)


def not_found_error(resource: str = "Resource") -> Tuple[Dict[str, Any], int]:
    """Return a standardized 404 not-found error."""
    return build_api_error("not_found", f"{resource} not found.", http_status=404)


def unauthorized_error(message: str = "Authentication required.") -> Tuple[Dict[str, Any], int]:
    """Return a standardized 401 unauthorized error."""
    return build_api_error("unauthorized", message, http_status=401)


def internal_server_error(request_id: Optional[str] = None) -> Tuple[Dict[str, Any], int]:
    """Return a standardized 500 error without exposing raw exception text."""
    return build_api_error(
        "internal_error",
        "An unexpected server error occurred. Please try again later.",
        http_status=500,
        request_id=request_id,
    )
