"""Service check history storage, retention pruning, and uptime timeline calculations (#2948).

Stores timestamped health-check results, prunes expired history beyond the
configured retention window, and calculates 24-hour and 7-day uptime percentages
and timelines while marking intervals without checks as ``unknown`` (never healthy).
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import config as _app_config
from utils.utc_datetime import parse_utc_timestamp, utc_now

logger = logging.getLogger(__name__)

DEFAULT_RETENTION_DAYS = 14
DEFAULT_DEGRADED_WEIGHT = 0.0  # Strict uptime: only 'operational' counts as healthy unless configured

HEALTHY_STATUSES = frozenset({"operational"})
FAILURE_STATUSES = frozenset({"unavailable", "down", "outage", "critical"})
DEGRADED_STATUSES = frozenset({"degraded", "partial_outage", "maintenance", "investigating"})

TRACKED_SERVICE_KEYS = ("overall", "application", "database", "ai_integration")


def _default_db_path() -> str:
    return str(
        getattr(_app_config, "STATUS_HISTORY_DB_PATH", None)
        or getattr(_app_config, "DATABASE_PATH", None)
        or os.path.join("data", "campus_agent.db")
    )


def _open_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = str(db_path or _default_db_path())
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    conn = sqlite3.connect(target, timeout=5.0)
    conn.row_factory = sqlite3.Row
    ensure_status_history_table(conn)
    return conn


def ensure_status_history_table(conn: sqlite3.Connection) -> None:
    """Create the ``service_status_checks`` table and indexes idempotently."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS service_status_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service_key TEXT NOT NULL,
            status TEXT NOT NULL,
            checked_at TEXT NOT NULL,
            checked_at_ts REAL NOT NULL,
            latency_ms REAL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ssc_service_ts ON service_status_checks (service_key, checked_at_ts DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ssc_ts ON service_status_checks (checked_at_ts)"
    )
    conn.commit()


def _resolve_epoch_and_iso(checked_at: Optional[Any] = None) -> tuple[float, str]:
    if checked_at is None:
        dt = utc_now()
        return dt.timestamp(), dt.isoformat()
    if isinstance(checked_at, (int, float)) and not isinstance(checked_at, bool):
        ts = float(checked_at)
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        return ts, dt.isoformat()
    parsed = parse_utc_timestamp(checked_at)
    if parsed is None:
        dt = utc_now()
        return dt.timestamp(), dt.isoformat()
    return parsed.timestamp(), parsed.isoformat()


def prune_old_status_checks(
    retention_days: int = DEFAULT_RETENTION_DAYS,
    *,
    retention_seconds: Optional[float] = None,
    now_ts: Optional[float] = None,
    db_path: Optional[str] = None,
) -> int:
    """Delete stored status check records older than the configured retention period."""
    keep_secs = (
        float(retention_seconds)
        if retention_seconds is not None
        else max(1, int(retention_days)) * 86400.0
    )
    ref_ts = float(now_ts if now_ts is not None else time.time())
    cutoff_ts = ref_ts - keep_secs

    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM service_status_checks WHERE checked_at_ts < ?",
            (cutoff_ts,),
        )
        conn.commit()
        return max(0, cur.rowcount or 0)
    finally:
        conn.close()


def record_status_checks(
    checks: Iterable[Dict[str, Any]],
    *,
    checked_at: Optional[Any] = None,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    retention_seconds: Optional[float] = None,
    prune: bool = True,
    db_path: Optional[str] = None,
) -> int:
    """Persist one or more timestamped service check results and prune expired rows."""
    ts, iso_ts = _resolve_epoch_and_iso(checked_at)
    rows_to_insert = []
    for item in checks:
        key = str(item.get("service_key") or "").strip()
        status = str(item.get("status") or "unknown").strip().lower()
        latency = item.get("latency_ms")
        if key:
            rows_to_insert.append((
                key,
                status,
                iso_ts,
                ts,
                float(latency) if latency is not None else None,
            ))

    if not rows_to_insert:
        return 0

    conn = _open_conn(db_path)
    try:
        conn.executemany(
            """
            INSERT INTO service_status_checks (
                service_key, status, checked_at, checked_at_ts, latency_ms
            ) VALUES (?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )
        if prune:
            keep_secs = (
                float(retention_seconds)
                if retention_seconds is not None
                else max(1, int(retention_days)) * 86400.0
            )
            conn.execute(
                "DELETE FROM service_status_checks WHERE checked_at_ts < ?",
                (ts - keep_secs,),
            )
        conn.commit()
        return len(rows_to_insert)
    finally:
        conn.close()


def record_system_status_snapshot(
    payload: Dict[str, Any],
    *,
    checked_at: Optional[Any] = None,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    db_path: Optional[str] = None,
) -> int:
    """Persist overall and per-service results from a ``get_system_status`` payload."""
    entries: List[Dict[str, Any]] = []
    overall = payload.get("status")
    if overall:
        entries.append({
            "service_key": "overall",
            "status": overall,
            "latency_ms": payload.get("response_time_ms"),
        })
    services = payload.get("services") or {}
    if isinstance(services, dict):
        for svc_key, svc_data in services.items():
            if isinstance(svc_data, dict) and svc_data.get("status"):
                entries.append({
                    "service_key": svc_key,
                    "status": svc_data["status"],
                    "latency_ms": svc_data.get("latency_ms"),
                })

    check_ts = checked_at if checked_at is not None else payload.get("timestamp")
    return record_status_checks(
        entries,
        checked_at=check_ts,
        retention_days=retention_days,
        db_path=db_path,
    )


def _bucket_status(statuses: List[str]) -> str:
    """Collapse multiple checks in a single timeline bucket into one worst-case state."""
    if not statuses:
        return "unknown"
    lows = [s.lower() for s in statuses]
    if any(s in FAILURE_STATUSES for s in lows):
        return "unavailable"
    if any(s in DEGRADED_STATUSES for s in lows):
        return "degraded"
    if any(s in HEALTHY_STATUSES for s in lows):
        return "operational"
    return "unknown"


def _format_bucket_label(start_ts: float, end_ts: float, bucket_seconds: float) -> str:
    start_dt = datetime.fromtimestamp(start_ts, tz=timezone.utc)
    end_dt = datetime.fromtimestamp(end_ts, tz=timezone.utc)
    if bucket_seconds >= 86400:
        return start_dt.strftime("%b %d")
    return f"{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')} UTC"


def get_service_window_summary(
    service_key: str,
    *,
    window_hours: int,
    bucket_hours: int,
    now_ts: Optional[float] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute uptime % and timeline buckets for one service over ``window_hours``.

    Buckets with zero recorded checks are marked ``status='unknown'`` and are NEVER
    treated as healthy. When no checks exist anywhere in the window, ``uptime_pct``
    is ``None`` (displayed as Unknown / No data).
    """
    end_ts = float(now_ts if now_ts is not None else time.time())
    window_secs = float(window_hours) * 3600.0
    bucket_secs = float(bucket_hours) * 3600.0
    start_ts = end_ts - window_secs
    bucket_count = max(1, int(round(window_hours / bucket_hours)))

    conn = _open_conn(db_path)
    try:
        rows = conn.execute(
            """
            SELECT status, checked_at_ts
            FROM service_status_checks
            WHERE service_key = ? AND checked_at_ts > ? AND checked_at_ts <= ?
            ORDER BY checked_at_ts ASC
            """,
            (service_key, start_ts, end_ts),
        ).fetchall()
    finally:
        conn.close()

    buckets_data: List[List[str]] = [[] for _ in range(bucket_count)]
    total_checks = 0
    healthy_checks = 0
    degraded_checks = 0
    failed_checks = 0

    for row in rows:
        st = str(row["status"] or "unknown").strip().lower()
        ts_val = float(row["checked_at_ts"])
        if st == "unknown":
            continue
        total_checks += 1
        if st in HEALTHY_STATUSES:
            healthy_checks += 1
        elif st in DEGRADED_STATUSES:
            degraded_checks += 1
        else:
            failed_checks += 1

        idx = int((ts_val - start_ts) // bucket_secs)
        if idx >= bucket_count:
            idx = bucket_count - 1
        elif idx < 0:
            idx = 0
        buckets_data[idx].append(st)

    timeline: List[Dict[str, Any]] = []
    known_buckets = 0
    unknown_buckets = 0

    for i in range(bucket_count):
        b_start = start_ts + i * bucket_secs
        b_end = min(end_ts, b_start + bucket_secs)
        b_statuses = buckets_data[i]
        b_state = _bucket_status(b_statuses)
        if b_state == "unknown":
            unknown_buckets += 1
        else:
            known_buckets += 1
        timeline.append({
            "index": i,
            "start": datetime.fromtimestamp(b_start, tz=timezone.utc).isoformat(),
            "end": datetime.fromtimestamp(b_end, tz=timezone.utc).isoformat(),
            "label": _format_bucket_label(b_start, b_end, bucket_secs),
            "status": b_state,
            "check_count": len(b_statuses),
        })

    # Compute uptime percentage only over recorded checks; gaps remain unknown
    uptime_pct: Optional[float]
    if total_checks > 0:
        uptime_pct = round((healthy_checks / total_checks) * 100.0, 2)
    else:
        uptime_pct = None

    coverage_pct = round((known_buckets / bucket_count) * 100.0, 1) if bucket_count else 0.0

    return {
        "service_key": service_key,
        "window_hours": window_hours,
        "bucket_hours": bucket_hours,
        "uptime_pct": uptime_pct,
        "has_data": total_checks > 0,
        "total_checks": total_checks,
        "healthy_checks": healthy_checks,
        "degraded_checks": degraded_checks,
        "failed_checks": failed_checks,
        "known_buckets": known_buckets,
        "unknown_buckets": unknown_buckets,
        "total_buckets": bucket_count,
        "coverage_pct": coverage_pct,
        "timeline": timeline,
    }


def get_status_history_overview(
    service_keys: Optional[Iterable[str]] = None,
    *,
    now_ts: Optional[float] = None,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Build 24h and 7d uptime percentages and timelines for requested services."""
    keys = list(service_keys) if service_keys is not None else list(TRACKED_SERVICE_KEYS)
    ref_ts = float(now_ts if now_ts is not None else time.time())

    services_out: Dict[str, Dict[str, Any]] = {}
    for key in keys:
        w24 = get_service_window_summary(
            key,
            window_hours=24,
            bucket_hours=1,
            now_ts=ref_ts,
            db_path=db_path,
        )
        w7d = get_service_window_summary(
            key,
            window_hours=24 * 7,
            bucket_hours=24,
            now_ts=ref_ts,
            db_path=db_path,
        )
        services_out[key] = {
            "24h": w24,
            "7d": w7d,
        }

    overall_data = services_out.get("overall") or (
        next(iter(services_out.values())) if services_out else {"24h": {}, "7d": {}}
    )
    return {
        "retention_days": retention_days,
        "generated_at": datetime.fromtimestamp(ref_ts, tz=timezone.utc).isoformat(),
        "overall": overall_data,
        "services": services_out,
    }


__all__ = [
    "DEFAULT_RETENTION_DAYS",
    "TRACKED_SERVICE_KEYS",
    "ensure_status_history_table",
    "get_service_window_summary",
    "get_status_history_overview",
    "prune_old_status_checks",
    "record_status_checks",
    "record_system_status_snapshot",
]
