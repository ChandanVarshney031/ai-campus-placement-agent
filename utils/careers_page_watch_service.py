from __future__ import annotations

from datetime import datetime, timedelta, timezone
import ipaddress
import json
import logging
import os
import re
import socket
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request
from urllib import robotparser
import uuid

from bs4 import BeautifulSoup

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.job_url_extractor import (
    JobURLExtractionError,
    SSRFSecurityError,
    _check_integer_ip_notation,
    _parse_and_validate_url,
    _validate_resolved_addresses,
    is_ip_blocked,
)
from utils.utc_datetime import utc_now_iso

logger = logging.getLogger(__name__)

BOT_USER_AGENT = "AICampusPlacementBot/1.0 (+https://github.com/deepikagandla74/ai-campus-placement-agent)"
DEFAULT_MAX_WATCHED_PAGES = 10
MIN_HOST_CHECK_INTERVAL_SECONDS = 3600  # Never fetch same host more than once per hour

_NOISE_LINES = {
    "home",
    "about",
    "about us",
    "careers",
    "jobs",
    "privacy policy",
    "terms of service",
    "terms of use",
    "cookie policy",
    "cookies",
    "sign in",
    "log in",
    "login",
    "register",
    "menu",
    "skip to content",
    "follow us",
    "contact us",
    "all rights reserved",
}

_BOT_BLOCK_MARKERS = (
    "verify you are human",
    "captcha",
    "cloudflare",
    "access denied",
    "bot detection",
    "enable javascript and cookies",
    "unusual traffic",
)


class CareersWatchError(Exception):
    """Raised when careers page watch creation, update, or deletion fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_max_watched_pages() -> int:
    raw = os.getenv("CAREERS_WATCH_MAX_PAGES", str(DEFAULT_MAX_WATCHED_PAGES)).strip()
    try:
        val = int(raw)
        return max(1, min(100, val))
    except ValueError:
        return DEFAULT_MAX_WATCHED_PAGES


def validate_careers_url(raw_url: str) -> Tuple[str, str]:
    """Validate public HTTP(S) careers page URL against SSRF rules and return (clean_url, host)."""
    try:
        hostname, clean_host, _port = _parse_and_validate_url(raw_url)
        _check_integer_ip_notation(hostname, clean_host)
    except (SSRFSecurityError, JobURLExtractionError) as exc:
        raise CareersWatchError(str(exc), status_code=400) from exc

    try:
        literal_ip = ipaddress.ip_address(clean_host)
        blocked, reason = is_ip_blocked(literal_ip)
        if blocked:
            raise CareersWatchError(f"Blocked IP address: {reason}", status_code=400)
    except ValueError:
        pass

    return raw_url.strip(), hostname


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS careers_page_watches (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            careers_url TEXT NOT NULL,
            host TEXT NOT NULL,
            role_keywords TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            baseline_lines_json TEXT,
            last_checked_at TEXT NOT NULL DEFAULT '',
            last_check_status TEXT NOT NULL DEFAULT 'pending',
            last_error TEXT NOT NULL DEFAULT '',
            last_detected_titles_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_cpw_student ON careers_page_watches(student_id, created_at DESC)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS careers_host_rate_limits (
            host TEXT PRIMARY KEY,
            last_fetched_at TEXT NOT NULL,
            last_status TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS careers_watch_notifications (
            id TEXT PRIMARY KEY,
            watch_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            careers_url TEXT NOT NULL,
            new_titles_json TEXT NOT NULL,
            message TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_cwn_student ON careers_watch_notifications(student_id, created_at DESC)"
    )
    conn.commit()
    return conn


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def normalize_careers_page_text(raw_content: str) -> List[str]:
    """
    Normalize careers HTML/text into clean candidate job-title lines.
    Strips scripts/styles/navigation noise and deduplicates case-insensitively.
    """
    text_in = str(raw_content or "").strip()
    if not text_in:
        return []

    raw_candidates: List[str] = []
    if "<" in text_in and ">" in text_in:
        soup = BeautifulSoup(text_in, "html.parser")
        for tag in soup.find_all(["script", "style", "noscript", "svg", "nav", "footer"]):
            tag.decompose()
        for el in soup.find_all(["h1", "h2", "h3", "h4", "li", "a", "p", "div", "span"]):
            # Prefer leaf/role-like nodes over giant parent containers
            if el.name in ("div", "p") and el.find(["h1", "h2", "h3", "h4", "li", "a"]):
                continue
            txt = " ".join(el.get_text(" ", strip=True).split())
            if txt:
                raw_candidates.append(txt)
        if not raw_candidates:
            fallback = soup.get_text("\n", strip=True)
            raw_candidates.extend(fallback.splitlines())
    else:
        raw_candidates.extend(text_in.splitlines())

    normalized: List[str] = []
    seen_lower: set[str] = set()
    for line in raw_candidates:
        cleaned = " ".join(line.strip().split())
        if len(cleaned) < 4 or len(cleaned) > 140:
            continue
        low = cleaned.lower()
        if low in _NOISE_LINES:
            continue
        if re.fullmatch(r"[\d\s\-/:.,]+", cleaned):
            continue
        if re.match(r"^(updated|posted)\s+\d+\s+(min|minute|hour|day)s?\s+ago$", low):
            continue
        if low not in seen_lower:
            seen_lower.add(low)
            normalized.append(cleaned)

    return normalized


def detect_new_job_titles(
    *,
    previous_lines: Optional[List[str]],
    current_lines: List[str],
    role_keywords: str = "",
) -> List[str]:
    """Compare normalized line sets and return newly added job-title lines."""
    if previous_lines is None:
        return []
    prev_lower = {line.strip().lower() for line in previous_lines if line.strip()}
    added = [line for line in current_lines if line.strip().lower() not in prev_lower]

    kw_tokens = [
        tok.strip().lower()
        for tok in re.split(r"[,;\n]+", role_keywords or "")
        if tok.strip()
    ]
    if kw_tokens:
        filtered = [
            title
            for title in added
            if any(tok in title.lower() for tok in kw_tokens)
        ]
        return filtered
    return added


def check_robots_txt_allowed(
    robots_content: Optional[str],
    target_url: str,
    user_agent: str = BOT_USER_AGENT,
) -> bool:
    """Evaluate robots.txt content for the target URL using stdlib RobotFileParser."""
    if robots_content is None or not robots_content.strip():
        return True
    rp = robotparser.RobotFileParser()
    rp.parse(robots_content.splitlines())
    return bool(rp.can_fetch(user_agent, target_url))


def _default_http_fetcher(url: str, timeout: float = 8.0) -> Dict[str, Any]:
    """
    Safe live HTTP GET fetcher with DNS SSRF re-validation and explicit timeout handling.
    Returns {status_code, body, error}.
    """
    parsed = urllib_parse.urlsplit(url)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        addr_info = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        _validate_resolved_addresses(host, addr_info)
    except Exception as exc:
        return {"status_code": 0, "body": "", "error": f"DNS/SSRF check failed: {exc}", "kind": "fetch_error"}

    req = urllib_request.Request(
        url,
        headers={
            "User-Agent": BOT_USER_AGENT,
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.8",
        },
        method="GET",
    )
    try:
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200) or 200
            raw_bytes = resp.read(512_000)
            body = raw_bytes.decode("utf-8", errors="replace")
            return {"status_code": int(status), "body": body, "error": ""}
    except urllib_error.HTTPError as he:
        return {"status_code": int(he.code), "body": "", "error": f"HTTP {he.code}"}
    except (TimeoutError, socket.timeout) as te:
        return {"status_code": 0, "body": "", "error": f"Request timed out: {te}", "kind": "timeout"}
    except urllib_error.URLError as ue:
        reason = getattr(ue, "reason", ue)
        if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower():
            return {"status_code": 0, "body": "", "error": f"Request timed out: {reason}", "kind": "timeout"}
        return {"status_code": 0, "body": "", "error": f"Network error: {reason}", "kind": "fetch_error"}


def _row_to_watch_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": str(row["id"]),
        "company_name": str(row["company_name"]),
        "careers_url": str(row["careers_url"]),
        "host": str(row["host"]),
        "role_keywords": str(row["role_keywords"] or ""),
        "status": str(row["status"]),
        "has_baseline": row["baseline_lines_json"] is not None,
        "last_checked_at": str(row["last_checked_at"] or ""),
        "last_check_status": str(row["last_check_status"] or "pending"),
        "last_error": str(row["last_error"] or ""),
        "last_detected_titles": json.loads(row["last_detected_titles_json"] or "[]"),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def _row_to_notif_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": str(row["id"]),
        "watch_id": str(row["watch_id"]),
        "company_name": str(row["company_name"]),
        "careers_url": str(row["careers_url"]),
        "new_titles": json.loads(row["new_titles_json"] or "[]"),
        "message": str(row["message"]),
        "is_read": bool(row["is_read"]),
        "created_at": str(row["created_at"]),
    }


def get_student_watches_state(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return watched careers pages and change notifications scoped to the student."""
    owner = str(student_id or "").strip() or "default_student"
    max_pages = get_max_watched_pages()

    conn = _get_db_connection(db_path=db_path)
    try:
        w_rows = conn.execute(
            "SELECT * FROM careers_page_watches WHERE student_id = ? ORDER BY created_at DESC",
            (owner,),
        ).fetchall()
        n_rows = conn.execute(
            "SELECT * FROM careers_watch_notifications WHERE student_id = ? ORDER BY created_at DESC LIMIT 25",
            (owner,),
        ).fetchall()
        watches = [_row_to_watch_dict(r) for r in w_rows]
        notifications = [_row_to_notif_dict(r) for r in n_rows]
    finally:
        conn.close()

    unread_count = sum(1 for n in notifications if not n["is_read"])
    return {
        "watches": watches,
        "notifications": notifications,
        "unread_count": unread_count,
        "watch_count": len(watches),
        "max_watches": max_pages,
    }


def add_careers_watch(
    student_id: str,
    *,
    company_name: str,
    careers_url: str,
    role_keywords: str = "",
    max_watches: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Add a new company careers page watch enforcing URL safety and per-student cap."""
    owner = str(student_id or "").strip() or "default_student"
    clean_company = " ".join(str(company_name or "").strip().split())
    if not clean_company:
        raise CareersWatchError("Company name is required.")
    if len(clean_company) > 100:
        raise CareersWatchError("Company name must be 100 characters or fewer.")

    clean_url, host = validate_careers_url(careers_url)
    clean_keywords = " ".join(str(role_keywords or "").strip().split())[:200]
    limit = max_watches if max_watches is not None else get_max_watched_pages()

    conn = _get_db_connection(db_path=db_path)
    try:
        count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM careers_page_watches WHERE student_id = ?",
            (owner,),
        ).fetchone()
        if count_row and int(count_row["cnt"]) >= limit:
            raise CareersWatchError(
                f"Maximum limit of {limit} watched career pages reached. Pause or delete an existing watch first."
            )

        dup_row = conn.execute(
            "SELECT id FROM careers_page_watches WHERE student_id = ? AND careers_url = ?",
            (owner, clean_url),
        ).fetchone()
        if dup_row:
            raise CareersWatchError("You are already watching this careers page URL.")

        watch_id = uuid.uuid4().hex[:16]
        now_iso = utc_now_iso()
        conn.execute(
            """
            INSERT INTO careers_page_watches (
                id, student_id, company_name, careers_url, host, role_keywords,
                status, baseline_lines_json, last_checked_at, last_check_status,
                last_error, last_detected_titles_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'active', NULL, '', 'pending', '', '[]', ?, ?)
            """,
            (watch_id, owner, clean_company, clean_url, host, clean_keywords, now_iso, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_student_watches_state(owner, db_path=db_path)


def set_careers_watch_status(
    student_id: str,
    watch_id: str,
    status: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Pause or resume a watched careers page owned by the student."""
    owner = str(student_id or "").strip() or "default_student"
    clean_status = str(status or "").strip().lower()
    if clean_status not in ("active", "paused"):
        raise CareersWatchError("Status must be 'active' or 'paused'.")

    conn = _get_db_connection(db_path=db_path)
    try:
        cur = conn.execute(
            """
            UPDATE careers_page_watches
            SET status = ?, updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (clean_status, utc_now_iso(), watch_id, owner),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise CareersWatchError("Watched page not found.", status_code=404)
    finally:
        conn.close()

    return get_student_watches_state(owner, db_path=db_path)


def delete_careers_watch(
    student_id: str,
    watch_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Delete a watched careers page owned by the student."""
    owner = str(student_id or "").strip() or "default_student"
    conn = _get_db_connection(db_path=db_path)
    try:
        cur = conn.execute(
            "DELETE FROM careers_page_watches WHERE id = ? AND student_id = ?",
            (watch_id, owner),
        )
        conn.execute(
            "DELETE FROM careers_watch_notifications WHERE watch_id = ? AND student_id = ?",
            (watch_id, owner),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise CareersWatchError("Watched page not found.", status_code=404)
    finally:
        conn.close()

    return get_student_watches_state(owner, db_path=db_path)


def mark_watch_notifications_read(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    owner = str(student_id or "").strip() or "default_student"
    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            "UPDATE careers_watch_notifications SET is_read = 1 WHERE student_id = ?",
            (owner,),
        )
        conn.commit()
    finally:
        conn.close()
    return get_student_watches_state(owner, db_path=db_path)


def _is_host_rate_limited(conn: sqlite3.Connection, host: str, now_utc: datetime) -> bool:
    row = conn.execute(
        "SELECT last_fetched_at FROM careers_host_rate_limits WHERE host = ?",
        (host,),
    ).fetchone()
    if not row:
        return False
    prev = _parse_iso_utc(row["last_fetched_at"])
    if prev is None:
        return False
    return (now_utc - prev) < timedelta(seconds=MIN_HOST_CHECK_INTERVAL_SECONDS)


def _record_host_fetch(conn: sqlite3.Connection, host: str, now_utc: datetime, status: str) -> None:
    conn.execute(
        """
        INSERT INTO careers_host_rate_limits (host, last_fetched_at, last_status)
        VALUES (?, ?, ?)
        ON CONFLICT(host) DO UPDATE SET
            last_fetched_at = excluded.last_fetched_at,
            last_status = excluded.last_status
        """,
        (host, now_utc.isoformat().replace("+00:00", "Z"), status),
    )


def run_due_careers_watch_checks(
    *,
    student_id: Optional[str] = None,
    now_utc: Optional[datetime] = None,
    fetcher: Optional[Callable[[str], Dict[str, Any]]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Scheduled runner over active careers page watches:
      - Enforces at most 1 fetch per host per hour globally.
      - Checks robots.txt before fetching target careers pages.
      - Isolates bot blocks, HTTP errors, and timeouts so other watches still run.
      - Detects newly added normalized job titles and creates ONE notification with link.
    """
    effective_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = effective_now.isoformat().replace("+00:00", "Z")
    http_fetch = fetcher or _default_http_fetcher

    conn = _get_db_connection(db_path=db_path)
    results: List[Dict[str, Any]] = []
    notifications_created = 0

    try:
        if student_id:
            watches = conn.execute(
                "SELECT * FROM careers_page_watches WHERE student_id = ? AND status = 'active' ORDER BY created_at ASC",
                (student_id,),
            ).fetchall()
        else:
            watches = conn.execute(
                "SELECT * FROM careers_page_watches WHERE status = 'active' ORDER BY created_at ASC"
            ).fetchall()

        for row in watches:
            watch_id = str(row["id"])
            owner = str(row["student_id"])
            company_name = str(row["company_name"])
            target_url = str(row["careers_url"])
            host = str(row["host"])
            role_keywords = str(row["role_keywords"] or "")
            prev_raw = row["baseline_lines_json"]
            prev_lines: Optional[List[str]] = (
                json.loads(prev_raw) if prev_raw is not None else None
            )

            # Enforce global 1-fetch-per-host-per-hour ceiling
            if _is_host_rate_limited(conn, host, effective_now):
                conn.execute(
                    """
                    UPDATE careers_page_watches
                    SET last_check_status = 'rate_limited',
                        last_error = 'Host rate limit: maximum 1 fetch per hour.',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, watch_id),
                )
                conn.commit()
                results.append(
                    {
                        "watch_id": watch_id,
                        "company_name": company_name,
                        "status": "rate_limited",
                        "new_titles": [],
                    }
                )
                continue

            # Record host fetch timestamp BEFORE fetching so failures/timeouts also respect cooldown
            _record_host_fetch(conn, host, effective_now, "checking")
            conn.commit()

            try:
                parsed = urllib_parse.urlsplit(target_url)
                robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
                robots_resp = http_fetch(robots_url) or {}
                if int(robots_resp.get("status_code") or 0) == 200:
                    allowed = check_robots_txt_allowed(robots_resp.get("body"), target_url)
                    if not allowed:
                        msg = "Skipped: disallowed by site robots.txt policy."
                        conn.execute(
                            """
                            UPDATE careers_page_watches
                            SET last_checked_at = ?, last_check_status = 'blocked_by_robots',
                                last_error = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (now_iso, msg, now_iso, watch_id),
                        )
                        _record_host_fetch(conn, host, effective_now, "blocked_by_robots")
                        conn.commit()
                        results.append(
                            {
                                "watch_id": watch_id,
                                "company_name": company_name,
                                "status": "blocked_by_robots",
                                "error": msg,
                                "new_titles": [],
                            }
                        )
                        continue

                page_resp = http_fetch(target_url) or {}
                status_code = int(page_resp.get("status_code") or 0)
                body = str(page_resp.get("body") or "")
                err_kind = str(page_resp.get("kind") or "")
                err_msg = str(page_resp.get("error") or "")

                if err_kind == "timeout":
                    msg = err_msg or "Request timed out while checking careers page."
                    conn.execute(
                        """
                        UPDATE careers_page_watches
                        SET last_checked_at = ?, last_check_status = 'timeout',
                            last_error = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (now_iso, msg, now_iso, watch_id),
                    )
                    _record_host_fetch(conn, host, effective_now, "timeout")
                    conn.commit()
                    results.append(
                        {
                            "watch_id": watch_id,
                            "company_name": company_name,
                            "status": "timeout",
                            "error": msg,
                            "new_titles": [],
                        }
                    )
                    continue

                body_lower = body.lower()
                is_bot_blocked = status_code in (403, 429) or any(
                    marker in body_lower for marker in _BOT_BLOCK_MARKERS
                )
                if is_bot_blocked:
                    msg = (
                        f"Page blocked automated checks (HTTP {status_code or 'challenge'})."
                    )
                    conn.execute(
                        """
                        UPDATE careers_page_watches
                        SET last_checked_at = ?, last_check_status = 'bot_blocked',
                            last_error = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (now_iso, msg, now_iso, watch_id),
                    )
                    _record_host_fetch(conn, host, effective_now, "bot_blocked")
                    conn.commit()
                    results.append(
                        {
                            "watch_id": watch_id,
                            "company_name": company_name,
                            "status": "bot_blocked",
                            "error": msg,
                            "new_titles": [],
                        }
                    )
                    continue

                if status_code >= 400 or status_code == 0:
                    msg = err_msg or f"HTTP {status_code} while loading careers page."
                    conn.execute(
                        """
                        UPDATE careers_page_watches
                        SET last_checked_at = ?, last_check_status = 'fetch_error',
                            last_error = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (now_iso, msg, now_iso, watch_id),
                    )
                    _record_host_fetch(conn, host, effective_now, "fetch_error")
                    conn.commit()
                    results.append(
                        {
                            "watch_id": watch_id,
                            "company_name": company_name,
                            "status": "fetch_error",
                            "error": msg,
                            "new_titles": [],
                        }
                    )
                    continue

                current_lines = normalize_careers_page_text(body)
                if prev_lines is None:
                    conn.execute(
                        """
                        UPDATE careers_page_watches
                        SET baseline_lines_json = ?, last_checked_at = ?,
                            last_check_status = 'baseline_recorded', last_error = '', updated_at = ?
                        WHERE id = ?
                        """,
                        (json.dumps(current_lines), now_iso, now_iso, watch_id),
                    )
                    _record_host_fetch(conn, host, effective_now, "baseline_recorded")
                    conn.commit()
                    results.append(
                        {
                            "watch_id": watch_id,
                            "company_name": company_name,
                            "status": "baseline_recorded",
                            "new_titles": [],
                        }
                    )
                    continue

                new_titles = detect_new_job_titles(
                    previous_lines=prev_lines,
                    current_lines=current_lines,
                    role_keywords=role_keywords,
                )
                if new_titles:
                    notif_id = uuid.uuid4().hex[:16]
                    preview = ", ".join(new_titles[:3])
                    extra = f" (+{len(new_titles) - 3} more)" if len(new_titles) > 3 else ""
                    notif_msg = (
                        f"{company_name} posted new role(s): {preview}{extra}."
                    )
                    conn.execute(
                        """
                        INSERT INTO careers_watch_notifications (
                            id, watch_id, student_id, company_name, careers_url,
                            new_titles_json, message, is_read, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                        """,
                        (
                            notif_id,
                            watch_id,
                            owner,
                            company_name,
                            target_url,
                            json.dumps(new_titles),
                            notif_msg,
                            now_iso,
                        ),
                    )
                    notifications_created += 1
                    check_status = "new_openings"
                else:
                    check_status = "no_changes"

                conn.execute(
                    """
                    UPDATE careers_page_watches
                    SET baseline_lines_json = ?, last_checked_at = ?,
                        last_check_status = ?, last_error = '',
                        last_detected_titles_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(current_lines),
                        now_iso,
                        check_status,
                        json.dumps(new_titles),
                        now_iso,
                        watch_id,
                    ),
                )
                _record_host_fetch(conn, host, effective_now, check_status)
                conn.commit()
                results.append(
                    {
                        "watch_id": watch_id,
                        "company_name": company_name,
                        "status": check_status,
                        "new_titles": new_titles,
                    }
                )
            except Exception as exc:
                msg = f"Check failed safely: {exc}"
                logger.warning("Careers watch check error for %s: %s", watch_id, exc)
                conn.execute(
                    """
                    UPDATE careers_page_watches
                    SET last_checked_at = ?, last_check_status = 'fetch_error',
                        last_error = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now_iso, msg, now_iso, watch_id),
                )
                _record_host_fetch(conn, host, effective_now, "fetch_error")
                conn.commit()
                results.append(
                    {
                        "watch_id": watch_id,
                        "company_name": company_name,
                        "status": "fetch_error",
                        "error": msg,
                        "new_titles": [],
                    }
                )
    finally:
        conn.close()

    return {
        "checked_count": len(results),
        "notifications_created": notifications_created,
        "results": results,
    }
