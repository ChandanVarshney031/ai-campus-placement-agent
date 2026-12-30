"""Consistent pagination, limit clamping, and Flask list-endpoint guard (#3405)."""
from __future__ import annotations

import dataclasses
import json
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, TypeVar

T = TypeVar("T")

DEFAULT_LIST_LIMIT = 50
MAX_LIST_LIMIT = 100

LIST_PAYLOAD_COLLECTION_KEYS: Tuple[str, ...] = (
    "items",
    "applications",
    "offers",
    "notifications",
    "sessions",
    "attempts",
    "history",
    "notes",
    "goals",
    "blocks",
    "records",
    "entries",
    "events",
    "logs",
    "shares",
    "suggestions",
    "backups",
    "flags",
    "announcements",
    "disagreements",
    "drafts",
    "plans",
    "courses",
    "drives",
    "stories",
    "referrals",
    "benchmarks",
    "tracks",
    "rules",
    "programmes",
    "diffs",
    "puzzles",
    "challenges",
    "explainers",
    "skims",
    "versions",
    "questions",
    "scenarios",
    "topics",
    "explanations",
    "reflections",
    "trash",
    "results",
)


@dataclasses.dataclass(frozen=True)
class ListLimitParams:
    """Normalized, bounded pagination parameters parsed from request query args."""

    limit: int
    default_limit: int
    max_limit: int
    offset: int
    page: int
    requested_limit: Optional[str]
    was_clamped: bool
    clamp_reason: Optional[str]


def paginate_items(items: List[T], page: int = 1, per_page: int = 20) -> Dict[str, object]:
    """Slice ``items`` into page-indexed dictionary metadata (legacy helper)."""
    safe_per_page = max(1, min(MAX_LIST_LIMIT, per_page))
    total = len(items)
    total_pages = max(1, math.ceil(total / safe_per_page))
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * safe_per_page
    end = start + safe_per_page
    return {
        "items": items[start:end],
        "page": safe_page,
        "per_page": safe_per_page,
        "total": total,
        "total_pages": total_pages,
        "has_next": safe_page < total_pages,
        "has_prev": safe_page > 1,
    }


def _parse_int_strict(raw_val: Any) -> Optional[int]:
    """Parse integer string strictly without silently truncating floats."""
    text = str(raw_val).strip()
    if not text:
        return None
    try:
        return int(text, 10)
    except ValueError:
        return None


def parse_list_limit_params(
    args: Optional[Mapping[str, Any]],
    *,
    default_limit: int = DEFAULT_LIST_LIMIT,
    max_limit: int = MAX_LIST_LIMIT,
) -> ListLimitParams:
    """Parse and clamp ``limit`` / ``per_page`` and ``offset`` / ``page`` query parameters.

    Returns safe bounded values in ``[1, max_limit]`` along with explicit clamp status
    and human-readable notice when invalid or oversized limits are supplied.
    """
    if default_limit < 1 or max_limit < default_limit:
        raise ValueError("Invalid pagination bounds: require 1 <= default_limit <= max_limit.")

    query = args or {}
    raw_limit: Any = None
    if "limit" in query:
        raw_limit = query.get("limit")
    elif "per_page" in query:
        raw_limit = query.get("per_page")

    was_clamped = False
    clamp_reason: Optional[str] = None
    requested_str: Optional[str] = None if raw_limit is None else str(raw_limit).strip()

    if raw_limit is None:
        effective_limit = default_limit
    else:
        parsed_limit = _parse_int_strict(raw_limit)
        if parsed_limit is None:
            effective_limit = default_limit
            was_clamped = True
            clamp_reason = (
                f"Invalid limit value {requested_str!r}; defaulted to {default_limit} "
                f"(allowed range 1-{max_limit})."
            )
        elif parsed_limit < 1:
            effective_limit = 1
            was_clamped = True
            clamp_reason = (
                f"Requested limit {parsed_limit} is below minimum 1; "
                f"clamped to 1 (allowed range 1-{max_limit})."
            )
        elif parsed_limit > max_limit:
            effective_limit = max_limit
            was_clamped = True
            clamp_reason = (
                f"Requested limit {parsed_limit} exceeds maximum page size {max_limit}; "
                f"clamped to {max_limit}."
            )
        else:
            effective_limit = parsed_limit

    raw_page = query.get("page")
    page_val = _parse_int_strict(raw_page) if raw_page is not None else 1
    safe_page = page_val if (page_val is not None and page_val >= 1) else 1

    raw_offset = query.get("offset")
    if raw_offset is not None:
        parsed_offset = _parse_int_strict(raw_offset)
        safe_offset = parsed_offset if (parsed_offset is not None and parsed_offset >= 0) else 0
    else:
        safe_offset = (safe_page - 1) * effective_limit

    return ListLimitParams(
        limit=effective_limit,
        default_limit=default_limit,
        max_limit=max_limit,
        offset=safe_offset,
        page=safe_page,
        requested_limit=requested_str,
        was_clamped=was_clamped,
        clamp_reason=clamp_reason,
    )


def paginate_collection(
    items: Sequence[T],
    params: ListLimitParams,
    *,
    total: Optional[int] = None,
    already_sliced: bool = False,
) -> Tuple[List[T], Dict[str, Any]]:
    """Slice ``items`` according to ``params`` and build consistent pagination metadata."""
    all_items = list(items)
    total_count = len(all_items) if total is None else max(len(all_items), int(total))
    if already_sliced:
        sliced = all_items[: params.limit]
    else:
        sliced = all_items[params.offset : params.offset + params.limit]

    meta: Dict[str, Any] = {
        "limit": params.limit,
        "default_limit": params.default_limit,
        "max_limit": params.max_limit,
        "offset": params.offset,
        "page": params.page,
        "total": total_count,
        "returned": len(sliced),
        "has_more": (params.offset + len(sliced)) < total_count,
        "clamped": params.was_clamped,
    }
    if params.clamp_reason:
        meta["notice"] = params.clamp_reason
    return sliced, meta


def _find_collection_key(payload: Dict[str, Any], preferred_key: Optional[str]) -> Optional[str]:
    if preferred_key and isinstance(payload.get(preferred_key), list):
        return preferred_key
    for candidate in LIST_PAYLOAD_COLLECTION_KEYS:
        if isinstance(payload.get(candidate), list):
            return candidate
    return None


def build_pagination_headers(params: ListLimitParams) -> Dict[str, str]:
    """Build standard HTTP pagination headers reflecting applied limits and clamping."""
    headers = {
        "X-List-Limit": str(params.limit),
        "X-List-Default-Limit": str(params.default_limit),
        "X-List-Max-Limit": str(params.max_limit),
    }
    if params.was_clamped:
        headers["X-List-Limit-Clamped"] = "true"
        if params.clamp_reason:
            headers["X-List-Limit-Notice"] = params.clamp_reason
    return headers


def enforce_list_response_limits(
    payload: Dict[str, Any],
    args: Optional[Mapping[str, Any]],
    *,
    list_key: Optional[str] = None,
    default_limit: int = DEFAULT_LIST_LIMIT,
    max_limit: int = MAX_LIST_LIMIT,
    already_sliced: bool = False,
    total: Optional[int] = None,
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Apply bounded pagination to a JSON dictionary payload while preserving existing keys."""
    params = parse_list_limit_params(args, default_limit=default_limit, max_limit=max_limit)
    headers = build_pagination_headers(params)

    target_key = _find_collection_key(payload, list_key)
    if target_key is None:
        return payload, headers

    raw_items = payload[target_key]
    sliced, meta = paginate_collection(
        raw_items,
        params,
        total=total if total is not None else payload.get("total"),
        already_sliced=already_sliced,
    )

    updated = dict(payload)
    updated[target_key] = sliced
    updated["pagination"] = meta
    if "count" in updated and isinstance(updated["count"], int):
        updated["count"] = len(sliced)
    if params.clamp_reason:
        updated["limit_notice"] = params.clamp_reason

    return updated, headers


def paginated_json_response(
    payload: Dict[str, Any],
    *,
    list_key: Optional[str] = None,
    status_code: int = 200,
    default_limit: int = DEFAULT_LIST_LIMIT,
    max_limit: int = MAX_LIST_LIMIT,
    already_sliced: bool = False,
    total: Optional[int] = None,
):
    """Build a Flask JSON response applying `enforce_list_response_limits`."""
    from flask import jsonify, request

    updated, headers = enforce_list_response_limits(
        payload,
        request.args,
        list_key=list_key,
        default_limit=default_limit,
        max_limit=max_limit,
        already_sliced=already_sliced,
        total=total,
    )
    return jsonify(updated), status_code, headers


def register_list_endpoint_pagination_guard(app: Any) -> None:
    """Attach an after_request safety net bounding unpaginated GET /api JSON collections (#3405)."""

    @app.after_request
    def _enforce_api_list_limits(response):  # pragma: no cover - verified in Flask integration tests
        from flask import request

        if request.method != "GET" or not request.path.startswith("/api/"):
            return response
        if response.status_code != 200:
            return response
        if not response.is_json:
            return response
        if response.direct_passthrough:
            return response

        try:
            payload = response.get_json(silent=True)
        except Exception:
            return response
        if not isinstance(payload, dict):
            return response
        if "pagination" in payload and isinstance(payload["pagination"], dict):
            # Already paginated by handler; still ensure limit clamp headers if requested
            if "limit" in request.args or "per_page" in request.args:
                params = parse_list_limit_params(request.args)
                for hk, hv in build_pagination_headers(params).items():
                    response.headers.setdefault(hk, hv)
            return response

        if _find_collection_key(payload, None) is None:
            return response

        updated, headers = enforce_list_response_limits(payload, request.args)
        response.set_data(json.dumps(updated))
        for hk, hv in headers.items():
            response.headers[hk] = hv
        return response
