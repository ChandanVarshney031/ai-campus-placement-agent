"""
Privacy-Friendly Daily Feature Usage Counter Service (#1151)
============================================================
Maintains aggregate per-feature, per-day integer counters so maintainers can
see which placement platform features students use without third-party scripts
or any personal data.

Strict Privacy Guarantees:
- Counters store ONLY `(usage_date, feature_key, count)`.
- User IDs, student IDs, session IDs, IP addresses, user agents, request paths,
  and resume/interview content are NEVER accepted, processed, or stored.
- Granularity is strictly per UTC calendar day (`YYYY-MM-DD`) — no per-event
  timestamps exist.
- Counting can be disabled completely for any deployment via
  `FEATURE_USAGE_METRICS_ENABLED=false` or via the Admin opt-out toggle.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import config
from db.connection import get_connection, transaction

logger = logging.getLogger(__name__)

_SETTING_ENABLED_KEY = "feature_usage_metrics_enabled"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Color-blind-safe Okabe-Ito palette matching ChartPalette (#1151)
FEATURE_CATALOG: Dict[str, Dict[str, str]] = {
    "analysis_run": {
        "label": "Resume Analysis Run",
        "category": "Resume & ATS",
        "description": "Incremented once when a student initiates a resume placement analysis.",
        "color": "#0072B2",
    },
    "interview_started": {
        "label": "Mock Interview Started",
        "category": "Interview Prep",
        "description": "Incremented once when a new mock interview session is initialized.",
        "color": "#009E73",
    },
    "tracker_added": {
        "label": "Job Application Added",
        "category": "Application Tracker",
        "description": "Incremented once when a student logs a new application in the tracker.",
        "color": "#E69F00",
    },
    "coding_submitted": {
        "label": "Coding Practice Submitted",
        "category": "Coding & DSA",
        "description": "Incremented once when a student submits code for automated evaluation.",
        "color": "#CC79A7",
    },
    "cover_letter_generated": {
        "label": "Cover Letter Generated",
        "category": "Outreach",
        "description": "Incremented once when a tailored cover letter is generated.",
        "color": "#56B4E9",
    },
    "aptitude_started": {
        "label": "Aptitude Test Started",
        "category": "Aptitude",
        "description": "Incremented once when a timed aptitude practice set is started.",
        "color": "#D55E00",
    },
    "skills_quiz_started": {
        "label": "Skill Quiz Started",
        "category": "Skill Verification",
        "description": "Incremented once when a skill verification quiz attempt begins.",
        "color": "#F0E442",
    },
}


def ensure_feature_usage_tables(cursor: Any) -> None:
    """Ensures privacy-safe feature counter and opt-out setting tables exist."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feature_usage_daily (
            usage_date TEXT NOT NULL,
            feature_key TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (usage_date, feature_key)
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_feature_usage_daily_date "
        "ON feature_usage_daily (usage_date DESC)"
    )
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feature_usage_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _parse_bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    raw = str(value).strip().lower()
    if raw in ("true", "1", "yes", "on"):
        return True
    if raw in ("false", "0", "no", "off"):
        return False
    return default


def _is_env_opted_out() -> bool:
    """Checks deployment-level env/config opt-out flags."""
    if not _parse_bool(getattr(config, "FEATURE_USAGE_METRICS_ENABLED", True), default=True):
        return True
    env_raw = os.getenv("FEATURE_USAGE_METRICS_ENABLED")
    if env_raw is not None and not _parse_bool(env_raw, default=True):
        return True
    opt_out_raw = os.getenv("FEATURE_USAGE_METRICS_OPT_OUT")
    if opt_out_raw is not None and _parse_bool(opt_out_raw, default=False):
        return True
    return False


def _read_db_enabled_setting(db_path: Optional[str] = None) -> Optional[bool]:
    """Reads persisted opt-out setting from feature_usage_settings if set."""
    try:
        with get_connection(db_path) as conn:
            cursor = conn.cursor()
            ensure_feature_usage_tables(cursor)
            conn.commit()
            cursor.execute(
                "SELECT setting_value FROM feature_usage_settings WHERE setting_key = ?",
                (_SETTING_ENABLED_KEY,),
            )
            row = cursor.fetchone()
            if row is not None:
                return _parse_bool(row[0], default=True)
    except Exception as exc:
        logger.debug(f"Could not read feature usage setting: {exc}")
    return None


def is_deployment_env_opted_out() -> bool:
    """Returns True when environment/config forces counting off for the deployment."""
    try:
        from flask import current_app, has_app_context

        if has_app_context() and "FEATURE_USAGE_METRICS_ENABLED" in current_app.config:
            if current_app.config.get("FEATURE_USAGE_METRICS_ENABLED") is False:
                return True
    except Exception:
        pass
    return _is_env_opted_out()


def is_feature_usage_enabled(db_path: Optional[str] = None) -> bool:
    """
    Determines whether aggregate daily feature counting is currently active.

    Precedence:
    1. Flask `current_app.config['FEATURE_USAGE_METRICS_ENABLED']` when explicitly `False`.
    2. Deployment environment / `config.py` opt-out (`FEATURE_USAGE_METRICS_ENABLED=false`).
    3. Persisted admin toggle in `feature_usage_settings`.
    4. Default enabled (`True`).
    """
    if is_deployment_env_opted_out():
        return False

    db_setting = _read_db_enabled_setting(db_path=db_path)
    if db_setting is not None:
        return db_setting

    return True


def set_feature_usage_enabled(enabled: bool, db_path: Optional[str] = None) -> bool:
    """Persists deployment opt-out/opt-in preference in `feature_usage_settings`."""
    normalized = bool(enabled)
    val_str = "true" if normalized else "false"
    now_iso = datetime.now(timezone.utc).isoformat()

    with transaction(db_path) as cursor:
        ensure_feature_usage_tables(cursor)
        cursor.execute(
            """
            INSERT INTO feature_usage_settings (setting_key, setting_value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value = excluded.setting_value,
                updated_at = excluded.updated_at
            """,
            (_SETTING_ENABLED_KEY, val_str, now_iso),
        )

    return normalized


def _normalize_usage_date(usage_date: Optional[str]) -> str:
    if usage_date and _DATE_RE.match(str(usage_date).strip()):
        return str(usage_date).strip()
    return datetime.now(timezone.utc).date().isoformat()


def record_feature_usage(
    feature_key: str,
    *,
    usage_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> bool:
    """
    Atomically increments the aggregate daily counter for a known `feature_key`.

    Accepts NO user identifiers, IP addresses, session IDs, or request content.
    Returns True if a counter was incremented, False if disabled or key invalid.
    """
    normalized_key = (feature_key or "").strip().lower()
    if normalized_key not in FEATURE_CATALOG:
        return False

    if not is_feature_usage_enabled(db_path=db_path):
        return False

    day_str = _normalize_usage_date(usage_date)

    try:
        with transaction(db_path) as cursor:
            ensure_feature_usage_tables(cursor)
            cursor.execute(
                """
                INSERT INTO feature_usage_daily (usage_date, feature_key, count)
                VALUES (?, ?, 1)
                ON CONFLICT(usage_date, feature_key) DO UPDATE SET
                    count = feature_usage_daily.count + 1
                """,
                (day_str, normalized_key),
            )
        return True
    except Exception as exc:
        logger.debug(f"Could not increment feature usage counter '{normalized_key}': {exc}")
        return False


def get_privacy_documented_counters() -> List[Dict[str, str]]:
    """Returns exact metadata about every counted feature for `/privacy` transparency."""
    return [
        {
            "feature_key": key,
            "label": meta["label"],
            "category": meta["category"],
            "description": meta["description"],
        }
        for key, meta in FEATURE_CATALOG.items()
    ]


def get_feature_usage_summary(
    days: int = 30,
    feature: Optional[str] = None,
    end_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Aggregates daily counts per feature over the requested window for the admin dashboard.
    Returns zero-filled calendar date series so charts align cleanly across features.
    """
    safe_days = max(1, min(365, int(days or 30)))
    clean_feature = (feature or "").strip().lower()
    if clean_feature == "all" or clean_feature not in FEATURE_CATALOG:
        clean_feature = ""

    if end_date and _DATE_RE.match(str(end_date).strip()):
        end_dt = date.fromisoformat(str(end_date).strip())
    else:
        end_dt = datetime.now(timezone.utc).date()

    start_dt = end_dt - timedelta(days=safe_days - 1)
    start_str = start_dt.isoformat()
    end_str = end_dt.isoformat()

    dates: List[str] = [
        (start_dt + timedelta(days=offset)).isoformat()
        for offset in range(safe_days)
    ]

    active_keys = [clean_feature] if clean_feature else list(FEATURE_CATALOG.keys())
    counts_by_day_feature: Dict[str, Dict[str, int]] = {
        d: {k: 0 for k in active_keys}
        for d in dates
    }

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        ensure_feature_usage_tables(cursor)
        conn.commit()

        if clean_feature:
            cursor.execute(
                """
                SELECT usage_date, feature_key, count
                FROM feature_usage_daily
                WHERE usage_date >= ? AND usage_date <= ? AND feature_key = ?
                ORDER BY usage_date ASC, feature_key ASC
                """,
                (start_str, end_str, clean_feature),
            )
        else:
            cursor.execute(
                """
                SELECT usage_date, feature_key, count
                FROM feature_usage_daily
                WHERE usage_date >= ? AND usage_date <= ?
                ORDER BY usage_date ASC, feature_key ASC
                """,
                (start_str, end_str),
            )
        raw_rows = cursor.fetchall()

    for row in raw_rows:
        d_str = str(row[0])
        f_key = str(row[1])
        c_val = int(row[2] or 0)
        if d_str in counts_by_day_feature and f_key in counts_by_day_feature[d_str]:
            counts_by_day_feature[d_str][f_key] = c_val

    features_series: List[Dict[str, Any]] = []
    totals_by_feature: Dict[str, int] = {}
    for f_key in active_keys:
        meta = FEATURE_CATALOG[f_key]
        daily_counts = [counts_by_day_feature[d][f_key] for d in dates]
        f_total = sum(daily_counts)
        totals_by_feature[f_key] = f_total
        features_series.append({
            "feature_key": f_key,
            "label": meta["label"],
            "category": meta["category"],
            "color": meta["color"],
            "daily_counts": daily_counts,
            "total": f_total,
        })

    # Table rows containing non-zero daily counts plus daily totals matrix (most recent first)
    daily_rows: List[Dict[str, Any]] = []
    daily_table_rows: List[Dict[str, Any]] = []
    for d_str in reversed(dates):
        day_counts = counts_by_day_feature[d_str]
        day_total = sum(day_counts.values())
        daily_table_rows.append({
            "date": d_str,
            "counts": dict(day_counts),
            "total": day_total,
        })
        for f_key in active_keys:
            cnt = day_counts[f_key]
            if cnt > 0:
                daily_rows.append({
                    "date": d_str,
                    "feature_key": f_key,
                    "feature_label": FEATURE_CATALOG[f_key]["label"],
                    "count": cnt,
                })

    total_events = sum(totals_by_feature.values())
    active_days = sum(1 for row in daily_table_rows if row["total"] > 0)
    top_feature = None
    if total_events > 0 and features_series:
        top_entry = max(features_series, key=lambda item: item["total"])
        if top_entry["total"] > 0:
            top_feature = {
                "feature_key": top_entry["feature_key"],
                "label": top_entry["label"],
                "total": top_entry["total"],
            }

    return {
        "enabled": is_feature_usage_enabled(db_path=db_path),
        "env_opted_out": is_deployment_env_opted_out(),
        "days": safe_days,
        "start_date": start_str,
        "end_date": end_str,
        "selected_feature": clean_feature or "all",
        "dates": dates,
        "features": features_series,
        "totals_by_feature": totals_by_feature,
        "total_events": total_events,
        "active_days": active_days,
        "top_feature": top_feature,
        "daily_rows": daily_rows,
        "daily_table_rows": daily_table_rows,
        "catalog": get_privacy_documented_counters(),
    }


def reset_feature_usage_counters(db_path: Optional[str] = None) -> int:
    """Deletes all stored daily feature usage counters and returns deleted row count."""
    with transaction(db_path) as cursor:
        ensure_feature_usage_tables(cursor)
        cursor.execute("DELETE FROM feature_usage_daily")
        return cursor.rowcount


def export_feature_usage_csv(
    days: int = 30,
    feature: Optional[str] = None,
    end_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> str:
    """Exports daily feature counts as a plain CSV string (date, feature, label, count)."""
    summary = get_feature_usage_summary(
        days=days,
        feature=feature,
        end_date=end_date,
        db_path=db_path,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "feature_key", "feature_label", "count"])
    for row in summary["daily_rows"]:
        writer.writerow([row["date"], row["feature_key"], row["feature_label"], row["count"]])
    return buf.getvalue()


def get_privacy_safe_feature_counters(
    days: int = 30,
    feature: Optional[str] = None,
    end_date: Optional[str] = None,
    threshold: Optional[int] = None,
    granularity: Optional[int] = None,
    is_admin: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns aggregated feature counters formatted with threshold suppression (`fewer than N`)
    and granularity rounding; raw integers are exposed only when `is_admin=True` (#2942).
    """
    from utils.privacy_counter_service import (
        anonymize_group_counters,
        format_privacy_counter,
        get_privacy_counter_policy,
    )

    summary = get_feature_usage_summary(
        days=days,
        feature=feature,
        end_date=end_date,
        db_path=db_path,
    )
    return {
        "enabled": summary["enabled"],
        "days": summary["days"],
        "start_date": summary["start_date"],
        "end_date": summary["end_date"],
        "total_events": format_privacy_counter(
            summary["total_events"],
            threshold=threshold,
            granularity=granularity,
            is_admin=is_admin,
        ),
        "features": anonymize_group_counters(
            summary["totals_by_feature"],
            threshold=threshold,
            granularity=granularity,
            is_admin=is_admin,
        ),
        "policy": get_privacy_counter_policy(
            threshold=threshold,
            granularity=granularity,
        ),
        "is_admin": bool(is_admin),
    }
