"""
Public Coding Profile Snapshot Service (#1941).

Fetches public problem-solving totals, difficulty splits, and contest ratings
from supported competitive coding platforms (LeetCode & Codeforces) using
unauthenticated public endpoints with strict timeouts and configurable caching.
No credentials, passwords, cookies, or API tokens are collected or sent.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import config
from db.connection import open_sqlite_connection


SUPPORTED_PLATFORMS: Tuple[str, ...] = ("leetcode", "codeforces")
PLATFORM_LABELS: Dict[str, str] = {
    "leetcode": "LeetCode",
    "codeforces": "Codeforces",
}

_VALID_HANDLE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

_LEETCODE_GRAPHQL_URL = "https://leetcode.com/graphql"
_LEETCODE_QUERY = (
    "query userPublicProfile($username: String!) {"
    " matchedUser(username: $username) {"
    "   username"
    "   profile { ranking }"
    "   submitStatsGlobal { acSubmissionNum { difficulty count } }"
    " }"
    " userContestRanking(username: $username) { rating attendedContestsCount }"
    "}"
)
_CODEFORCES_INFO_URL = "https://codeforces.com/api/user.info?handles={handle}"
_CODEFORCES_STATUS_URL = "https://codeforces.com/api/user.status?handle={handle}&from=1&count=1000"

_CACHE_LOCK = threading.Lock()
_PROFILE_CACHE: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}


def clear_coding_profile_cache() -> None:
    """Clear all cached public coding profile responses."""
    with _CACHE_LOCK:
        _PROFILE_CACHE.clear()


def normalize_coding_handle(raw_input: Optional[str], platform: str) -> Tuple[str, bool]:
    """Normalize a username or profile URL and return ``(handle, is_valid)``."""
    raw = (raw_input or "").strip()
    if not raw:
        return "", True  # blank means not configured

    cleaned = raw.rstrip("/")
    lower = cleaned.lower()
    if platform == "leetcode" and "leetcode.com/" in lower:
        tail = cleaned[lower.rfind("leetcode.com/") + len("leetcode.com/") :]
        parts = [p for p in tail.split("/") if p]
        if parts and parts[0].lower() == "u" and len(parts) > 1:
            cleaned = parts[1]
        elif parts:
            cleaned = parts[0]
    elif platform == "codeforces" and "codeforces.com/" in lower:
        tail = cleaned[lower.rfind("codeforces.com/") + len("codeforces.com/") :]
        parts = [p for p in tail.split("/") if p]
        if parts and parts[0].lower() == "profile" and len(parts) > 1:
            cleaned = parts[1]
        elif parts:
            cleaned = parts[0]

    cleaned = cleaned.lstrip("@").strip()
    if not cleaned or not _VALID_HANDLE_RE.match(cleaned):
        return raw, False
    return cleaned, True


def _http_get_or_post_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 5.0,
    opener: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Perform unauthenticated public HTTP JSON call with explicit timeout."""
    headers = {
        "Accept": "application/json",
        "User-Agent": "AI-Campus-Placement-Agent/1.0",
    }
    data_bytes = None
    if method == "POST" and payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            raw = resp.read()
            text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
            return {"ok": True, "status": getattr(resp, "status", 200), "data": json.loads(text) if text else {}}
    except urllib.error.HTTPError as exc:
        body_data: Any = None
        try:
            body_raw = exc.read()
            body_txt = body_raw.decode("utf-8") if isinstance(body_raw, (bytes, bytearray)) else str(body_raw)
            body_data = json.loads(body_txt)
        except Exception:
            body_data = None
        if exc.code == 404:
            return {"ok": False, "status": 404, "not_found": True, "data": body_data}
        if exc.code == 400 and isinstance(body_data, dict) and "not found" in str(body_data.get("comment", "")).lower():
            return {"ok": False, "status": 400, "not_found": True, "data": body_data}
        return {"ok": False, "status": exc.code, "unreachable": True, "error": f"HTTP {exc.code}"}
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
        return {"ok": False, "status": 0, "unreachable": True, "error": str(exc)}


def fetch_leetcode_public_stats(
    username: str,
    *,
    timeout: float = 5.0,
    opener: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Fetch solved count, difficulty split, and contest rating for a public LeetCode handle."""
    res = _http_get_or_post_json(
        _LEETCODE_GRAPHQL_URL,
        method="POST",
        payload={"query": _LEETCODE_QUERY, "variables": {"username": username}},
        timeout=timeout,
        opener=opener,
    )
    if not res.get("ok"):
        if res.get("not_found"):
            return {
                "platform": "leetcode",
                "platform_label": "LeetCode",
                "username": username,
                "ok": False,
                "status": "not_found",
                "error": f"Public LeetCode profile '{username}' was not found.",
            }
        return {
            "platform": "leetcode",
            "platform_label": "LeetCode",
            "username": username,
            "ok": False,
            "status": "unreachable",
            "error": "LeetCode public endpoint is temporarily unreachable or timed out.",
        }

    payload = res.get("data") or {}
    root = payload.get("data") if isinstance(payload, dict) and "data" in payload else payload
    matched = root.get("matchedUser") if isinstance(root, dict) else None
    if not matched:
        return {
            "platform": "leetcode",
            "platform_label": "LeetCode",
            "username": username,
            "ok": False,
            "status": "not_found",
            "error": f"Public LeetCode profile '{username}' was not found.",
        }

    ac_nums = ((matched.get("submitStatsGlobal") or {}).get("acSubmissionNum") or [])
    diff_counts = {"easy": 0, "medium": 0, "hard": 0}
    total_solved = 0
    for item in ac_nums:
        diff = str(item.get("difficulty") or "").strip().lower()
        count = int(item.get("count") or 0)
        if diff == "all":
            total_solved = count
        elif diff in diff_counts:
            diff_counts[diff] = count
    if total_solved == 0:
        total_solved = sum(diff_counts.values())

    contest = root.get("userContestRanking") or {}
    raw_rating = contest.get("rating")
    rating = round(float(raw_rating)) if raw_rating is not None else None
    ranking = ((matched.get("profile") or {}).get("ranking"))

    return {
        "platform": "leetcode",
        "platform_label": "LeetCode",
        "username": matched.get("username") or username,
        "profile_url": f"https://leetcode.com/u/{urllib.parse.quote(username)}/",
        "ok": True,
        "status": "ok",
        "total_solved": total_solved,
        "difficulty_split": diff_counts,
        "rating": rating,
        "rank_label": f"Rank #{ranking}" if ranking else "Unranked",
    }


def fetch_codeforces_public_stats(
    username: str,
    *,
    timeout: float = 5.0,
    opener: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Fetch solved count, difficulty split, and rating for a public Codeforces handle."""
    quoted = urllib.parse.quote(username)
    info_res = _http_get_or_post_json(
        _CODEFORCES_INFO_URL.format(handle=quoted),
        method="GET",
        timeout=timeout,
        opener=opener,
    )
    if not info_res.get("ok"):
        if info_res.get("not_found"):
            return {
                "platform": "codeforces",
                "platform_label": "Codeforces",
                "username": username,
                "ok": False,
                "status": "not_found",
                "error": f"Public Codeforces handle '{username}' was not found.",
            }
        return {
            "platform": "codeforces",
            "platform_label": "Codeforces",
            "username": username,
            "ok": False,
            "status": "unreachable",
            "error": "Codeforces public API is temporarily unreachable or timed out.",
        }

    info_json = info_res.get("data") or {}
    if info_json.get("status") != "OK" or not info_json.get("result"):
        return {
            "platform": "codeforces",
            "platform_label": "Codeforces",
            "username": username,
            "ok": False,
            "status": "not_found",
            "error": f"Public Codeforces handle '{username}' was not found.",
        }

    user_info = info_json["result"][0]
    rating = user_info.get("rating")
    rank_label = str(user_info.get("rank") or "unrated").title()

    diff_counts = {"easy": 0, "medium": 0, "hard": 0}
    solved_keys = set()
    status_res = _http_get_or_post_json(
        _CODEFORCES_STATUS_URL.format(handle=quoted),
        method="GET",
        timeout=timeout,
        opener=opener,
    )
    if status_res.get("ok") and isinstance(status_res.get("data"), dict):
        for sub in status_res["data"].get("result") or []:
            if sub.get("verdict") != "OK":
                continue
            prob = sub.get("problem") or {}
            key = (prob.get("contestId"), prob.get("index"), prob.get("name"))
            if key in solved_keys:
                continue
            solved_keys.add(key)
            prob_rating = prob.get("rating")
            if prob_rating is None or int(prob_rating) <= 1100:
                diff_counts["easy"] += 1
            elif int(prob_rating) <= 1600:
                diff_counts["medium"] += 1
            else:
                diff_counts["hard"] += 1

    return {
        "platform": "codeforces",
        "platform_label": "Codeforces",
        "username": user_info.get("handle") or username,
        "profile_url": f"https://codeforces.com/profile/{quoted}",
        "ok": True,
        "status": "ok",
        "total_solved": len(solved_keys),
        "difficulty_split": diff_counts,
        "rating": int(rating) if rating is not None else None,
        "rank_label": rank_label,
    }


_FETCHERS = {
    "leetcode": fetch_leetcode_public_stats,
    "codeforces": fetch_codeforces_public_stats,
}


def fetch_platform_profile(
    platform: str,
    raw_username: Optional[str],
    *,
    ttl_seconds: Optional[int] = None,
    timeout_seconds: Optional[float] = None,
    force_refresh: bool = False,
    opener: Optional[Callable[..., Any]] = None,
    now_fn: Optional[Callable[[], float]] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch and TTL-cache public stats for one platform, returning None if username blank."""
    norm_handle, is_valid = normalize_coding_handle(raw_username, platform)
    if not norm_handle and is_valid:
        return None
    if not is_valid:
        return {
            "platform": platform,
            "platform_label": PLATFORM_LABELS.get(platform, platform.title()),
            "username": norm_handle,
            "ok": False,
            "status": "invalid_username",
            "cached": False,
            "error": (
                f"Invalid {PLATFORM_LABELS.get(platform, platform)} username '{norm_handle}'. "
                "Use letters, numbers, '.', '_', or '-' only."
            ),
        }

    ttl = (
        int(getattr(config, "CODING_PROFILE_CACHE_TTL_SECONDS", 3600))
        if ttl_seconds is None
        else max(0, int(ttl_seconds))
    )
    timeout = (
        float(getattr(config, "CODING_PROFILE_REQUEST_TIMEOUT_SECONDS", 5.0))
        if timeout_seconds is None
        else max(0.5, float(timeout_seconds))
    )
    clock = now_fn or time.monotonic
    cache_key = (platform, norm_handle.lower())

    if ttl > 0 and not force_refresh:
        with _CACHE_LOCK:
            cached_entry = _PROFILE_CACHE.get(cache_key)
            if cached_entry is not None:
                cached_at, cached_payload = cached_entry
                if (clock() - cached_at) < ttl:
                    return {**cached_payload, "cached": True}

    fetcher = _FETCHERS.get(platform)
    if not fetcher:
        return {
            "platform": platform,
            "platform_label": platform.title(),
            "username": norm_handle,
            "ok": False,
            "status": "unsupported",
            "cached": False,
            "error": f"Platform '{platform}' is not supported.",
        }

    fresh = fetcher(norm_handle, timeout=timeout, opener=opener)
    fresh["cached"] = False
    fresh["fetched_at"] = datetime.now(timezone.utc).isoformat()

    if fresh.get("ok") and ttl > 0:
        with _CACHE_LOCK:
            _PROFILE_CACHE[cache_key] = (clock(), dict(fresh))

    return fresh


def build_coding_profile_snapshot(
    handles: Optional[Dict[str, Optional[str]]],
    *,
    ttl_seconds: Optional[int] = None,
    timeout_seconds: Optional[float] = None,
    force_refresh: bool = False,
    opener: Optional[Callable[..., Any]] = None,
    now_fn: Optional[Callable[[], float]] = None,
) -> Dict[str, Any]:
    """Assemble combined coding readiness snapshot across configured platforms."""
    clean_handles = handles if isinstance(handles, dict) else {}
    effective_ttl = (
        int(getattr(config, "CODING_PROFILE_CACHE_TTL_SECONDS", 3600))
        if ttl_seconds is None
        else max(0, int(ttl_seconds))
    )

    platforms: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    total_solved = 0
    combined_diff = {"easy": 0, "medium": 0, "hard": 0}

    for platform in SUPPORTED_PLATFORMS:
        raw_user = clean_handles.get(platform)
        entry = fetch_platform_profile(
            platform,
            raw_user,
            ttl_seconds=effective_ttl,
            timeout_seconds=timeout_seconds,
            force_refresh=force_refresh,
            opener=opener,
            now_fn=now_fn,
        )
        if entry is None:
            continue
        platforms.append(entry)
        if entry.get("ok"):
            total_solved += int(entry.get("total_solved") or 0)
            split = entry.get("difficulty_split") or {}
            for k in ("easy", "medium", "hard"):
                combined_diff[k] += int(split.get(k) or 0)
        else:
            errors.append(
                {
                    "platform": platform,
                    "platform_label": entry.get("platform_label", platform.title()),
                    "status": entry.get("status", "error"),
                    "message": entry.get("error", "Unable to load platform profile."),
                }
            )

    return {
        "configured": bool(platforms),
        "has_valid_profiles": any(p.get("ok") for p in platforms),
        "total_solved": total_solved,
        "difficulty_split": combined_diff,
        "platforms": platforms,
        "errors": errors,
        "cache_ttl_seconds": effective_ttl,
        "public_data_only": True,
    }


def _open_handles_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = str(db_path or getattr(config, "DATABASE_PATH", "placement_agent.db"))
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    conn = open_sqlite_connection(target)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS coding_profile_handles (
            student_id TEXT PRIMARY KEY,
            leetcode_username TEXT NOT NULL DEFAULT '',
            codeforces_username TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    return conn


def get_student_coding_handles(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, str]:
    """Load saved public coding handles for a student (never credentials)."""
    conn = _open_handles_db(db_path)
    try:
        row = conn.execute(
            "SELECT leetcode_username, codeforces_username FROM coding_profile_handles WHERE student_id = ?",
            (student_id,),
        ).fetchone()
        if not row:
            return {"leetcode": "", "codeforces": ""}
        return {
            "leetcode": str(row["leetcode_username"] or ""),
            "codeforces": str(row["codeforces_username"] or ""),
        }
    finally:
        conn.close()


def save_student_coding_handles(
    student_id: str,
    *,
    leetcode_username: Optional[str] = None,
    codeforces_username: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, str]:
    """Persist normalized public coding usernames for a student."""
    lc_clean, lc_valid = normalize_coding_handle(leetcode_username, "leetcode")
    cf_clean, cf_valid = normalize_coding_handle(codeforces_username, "codeforces")
    lc_val = lc_clean if lc_valid else (leetcode_username or "").strip()
    cf_val = cf_clean if cf_valid else (codeforces_username or "").strip()

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _open_handles_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO coding_profile_handles (
                student_id, leetcode_username, codeforces_username, updated_at
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                leetcode_username = excluded.leetcode_username,
                codeforces_username = excluded.codeforces_username,
                updated_at = excluded.updated_at
            """,
            (student_id, lc_val, cf_val, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {"leetcode": lc_val, "codeforces": cf_val}
