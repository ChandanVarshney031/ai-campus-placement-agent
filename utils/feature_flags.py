"""Lightweight feature-flag evaluation helper with deterministic rollout.

Supports kill-switching and percentage-based per-user gradual rollouts.
"""

from __future__ import annotations

import hashlib
from typing import Dict


            result = []
            # Combine registered flags and any ad-hoc flags in DB
            all_keys = set(REGISTERED_FLAGS.keys()) | set(db_rows.keys())

            for key in sorted(all_keys):
                reg = REGISTERED_FLAGS.get(key, {})
                db_data = db_rows.get(key)
                env_override = _get_env_flag_default(key)

                if db_data:
                    is_enabled = bool(db_data["is_enabled"])
                    rollout_pct = int(db_data["rollout_percentage"])
                    desc = db_data.get("description") or reg.get("description") or "Custom feature flag."
                    updated_at = db_data.get("updated_at")
                    has_db_record = True
                else:
                    is_enabled = reg.get("default_enabled", False) if env_override is None else env_override
                    rollout_pct = reg.get("default_rollout_percentage", 100)
                    desc = reg.get("description", "Custom feature flag.")
                    updated_at = None
                    has_db_record = False

                result.append({
                    "key": key,
                    "env_var": reg.get("env_var", f"FEATURE_{key.upper()}"),
                    "default_enabled": bool(reg.get("default_enabled", False)),
                    "description": desc,
                    "is_enabled": is_enabled,
                    "rollout_percentage": rollout_pct,
                    "env_override": env_override,
                    "has_db_record": has_db_record,
                    "updated_at": updated_at,
                })

            return result
        finally:
            if close_after:
                conn.close()

    def get_flag(self, flag_key: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
        """Retrieves details of a specific feature flag."""
        flags = self.list_flags(conn=conn)
        clean = _normalize_flag_key(flag_key)
        for f in flags:
            if f["key"] == clean:
                return f
        return None

    def set_flag(
        self,
        flag_key: str,
        is_enabled: bool,
        rollout_percentage: int = 100,
        description: Optional[str] = None,
        admin_id: str = "admin",
        ip_address: Optional[str] = None,
        conn: Optional[sqlite3.Connection] = None,
    ) -> Tuple[bool, str]:
        """
        Creates or updates a feature flag and records an audit log entry.
        """
        clean_key = _normalize_flag_key(flag_key)
        if not clean_key:
            return False, "Invalid flag key."

        rollout_pct = max(0, min(100, int(rollout_percentage)))

        close_after = False
        if conn is None:
            conn = get_db_connection()
            close_after = True

        try:
            cursor = conn.cursor()
            self._ensure_tables_cursor(cursor)

            cursor.execute(
                "SELECT is_enabled, rollout_percentage, description FROM feature_flags WHERE key = ?",
                (clean_key,),
            )
            existing = cursor.fetchone()

            prev_state = {
                "is_enabled": bool(existing["is_enabled"]) if existing else None,
                "rollout_percentage": int(existing["rollout_percentage"]) if existing else None,
            }

            final_desc = description or (existing["description"] if existing else None) or REGISTERED_FLAGS.get(clean_key, {}).get("description", "Feature flag")

            cursor.execute(
                """
                INSERT OR REPLACE INTO feature_flags (key, description, is_enabled, rollout_percentage, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (clean_key, final_desc, 1 if is_enabled else 0, rollout_pct),
            )
            conn.commit()

            # Record audit log
            log_id = str(uuid.uuid4())
            new_state = {"is_enabled": is_enabled, "rollout_percentage": rollout_pct}
            action = "FLAG_CREATED" if not existing else ("FLAG_ENABLED" if is_enabled else "FLAG_DISABLED")

            cursor.execute(
                """
                INSERT INTO feature_flag_audit_logs (
                    id, flag_key, admin_id, action, previous_state, new_state, details, ip_address, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    log_id,
                    clean_key,
                    admin_id,
                    action,
                    json.dumps(prev_state),
                    json.dumps(new_state),
                    f"Rollout: {rollout_pct}%",
                    ip_address,
                ),
            )
            conn.commit()

            try:
                from utils.admin_audit_log_service import record_admin_audit_event

                record_admin_audit_event(
                    actor_id=admin_id or "admin",
                    action=action,
                    record_type="feature_flag",
                    record_id=clean_key,
                    summary=f"Flag '{clean_key}' {action.lower()} (rollout {rollout_pct}%)",
                    metadata={"previous_state": prev_state, "new_state": new_state},
                    ip_address=ip_address or "",
                )
            except Exception:
                pass

            status_text = "enabled" if is_enabled else "disabled"
            return True, f"Flag '{clean_key}' {status_text} with {rollout_pct}% rollout."
        except Exception as exc:
            logger.error(f"FeatureFlagService: Error setting flag '{clean_key}': {exc}")
            return False, f"Failed to update feature flag: {str(exc)}"
        finally:
            if close_after:
                conn.close()

    def get_audit_logs(
        self,
        flag_key: Optional[str] = None,
        limit: int = 50,
        conn: Optional[sqlite3.Connection] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieves audit trail of feature flag changes."""
        close_after = False
        if conn is None:
            conn = get_db_connection()
            close_after = True

        try:
            cursor = conn.cursor()
            self._ensure_tables_cursor(cursor)

            if flag_key:
                clean = _normalize_flag_key(flag_key)
                cursor.execute(
                    """
                    SELECT id, flag_key, admin_id, action, previous_state, new_state, details, ip_address, created_at
                    FROM feature_flag_audit_logs
                    WHERE flag_key = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (clean, limit),
                )
            else:
                cursor.execute(
                    """
                    SELECT id, flag_key, admin_id, action, previous_state, new_state, details, ip_address, created_at
                    FROM feature_flag_audit_logs
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                )

            return [dict(row) for row in cursor.fetchall()]
        finally:
            if close_after:
                conn.close()


# Global default instance
feature_flags = FeatureFlagService()


def is_feature_enabled(
    flag_key: str,
    user: Optional[Union[str, Dict[str, Any]]] = None,
    default: Optional[bool] = None,
def is_flag_enabled(
    flag_name: str,
    enabled: bool,
    rollout_pct: int = 100,
    user_id: str = "",
) -> bool:
    """Evaluate whether a feature flag is enabled for a given user."""
    if not enabled:
        return False
    pct = max(0, min(100, int(rollout_pct)))
    if pct >= 100:
        return True
    if pct <= 0:
        return False
    bucket_raw = f"{flag_name.strip().lower()}:{user_id.strip()}"
    bucket = int(hashlib.sha256(bucket_raw.encode("utf-8")).hexdigest()[:8], 16) % 100
    return bucket < pct
