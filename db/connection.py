"""
Database Connection & Transaction Manager (db/connection.py)
============================================================
Centralizes connection creation, row factory configuration, commit/rollback
transaction handling, resource cleanup, and PostgreSQL / SQLite backend
abstraction (Issues #786, #927).
"""

from contextlib import contextmanager
import logging
import os
import sqlite3
from typing import Any, Generator, List, Optional

import config
from utils.persistent_db import (
    DatabaseConfigurationError,
    DatabaseConnectionError,
    POSTGRES_SCHEMES,
    SQLITE_SCHEMES,
    connect_postgres,
    get_database_backend_type,
    get_database_url,
    get_table_columns,
    is_integrity_error,
    is_persistent_database_configured,
    is_postgres_connection,
    list_tables,
    parse_sqlite_url,
    table_exists,
    validate_database_url,
)

logger = logging.getLogger(__name__)

_UNSET = object()
_TRACKED_CONNECTIONS_ATTR = "_managed_db_connections"


def _active_flask_globals() -> Optional[Any]:
    """Return ``flask.g`` when executing inside an active Flask app/request context."""
    try:
        import flask

        has_app_ctx = getattr(flask, "has_app_context", None)
        if callable(has_app_ctx) and has_app_ctx():
            return getattr(flask, "g", None)
    except Exception:
        pass
    return None


def track_connection(conn: Any) -> Any:
    """Register a connection with the active Flask app context for teardown cleanup."""
    if conn is None:
        return conn
    g_obj = _active_flask_globals()
    if g_obj is None:
        return conn
    tracked = getattr(g_obj, _TRACKED_CONNECTIONS_ATTR, None)
    if tracked is None:
        tracked = []
        setattr(g_obj, _TRACKED_CONNECTIONS_ATTR, tracked)
    if not any(existing is conn for existing in tracked):
        tracked.append(conn)
    return conn


def get_tracked_request_connections() -> List[Any]:
    """Return a copy of connections tracked in the active Flask app context."""
    g_obj = _active_flask_globals()
    if g_obj is None:
        return []
    tracked = getattr(g_obj, _TRACKED_CONNECTIONS_ATTR, None)
    return list(tracked) if tracked else []


def close_request_connections(exception: Optional[BaseException] = None) -> int:
    """Roll back (on error) and close all connections opened during the request context."""
    g_obj = _active_flask_globals()
    if g_obj is None:
        return 0
    tracked = getattr(g_obj, _TRACKED_CONNECTIONS_ATTR, None)
    if not tracked:
        return 0
    setattr(g_obj, _TRACKED_CONNECTIONS_ATTR, [])
    closed_count = 0
    for conn in reversed(tracked):
        if exception is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        try:
            conn.close()
            closed_count += 1
        except Exception:
            pass
    return closed_count


def open_sqlite_connection(
    database: Any,
    *,
    timeout: Optional[float] = None,
    factory: Optional[Any] = None,
    uri: bool = False,
    check_same_thread: bool = True,
    isolation_level: Any = _UNSET,
    row_factory: Any = _UNSET,
    busy_timeout_ms: Optional[int] = None,
    wal_mode: bool = False,
    synchronous_normal: bool = False,
    track_request: bool = True,
    ensure_parent_dir: bool = False,
) -> sqlite3.Connection:
    """Open a SQLite connection via one centralized helper with FK enforcement and teardown tracking."""
    target = os.fspath(database) if isinstance(database, os.PathLike) else database
    if ensure_parent_dir and not uri and str(target) != ":memory:":
        parent_dir = os.path.dirname(os.path.abspath(str(target)))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

    resolved_busy_ms = _resolve_sqlite_busy_timeout_ms(busy_timeout_ms)
    resolved_timeout = (
        float(timeout)
        if timeout is not None
        else max(float(getattr(config, "SQLITE_CONNECTION_TIMEOUT", 10.0)), resolved_busy_ms / 1000.0)
    )

    connect_kwargs: dict[str, Any] = {"timeout": resolved_timeout}
    if uri:
        connect_kwargs["uri"] = True
    if not check_same_thread:
        connect_kwargs["check_same_thread"] = False
    if factory is not None:
        connect_kwargs["factory"] = factory
    elif track_request:
        try:
            from utils.performance_monitor import MonitoredConnection
            connect_kwargs["factory"] = MonitoredConnection
        except Exception:
            pass
    if isolation_level is not _UNSET:
        connect_kwargs["isolation_level"] = isolation_level

    conn = sqlite3.connect(target, **connect_kwargs)
    try:
        enable_sqlite_foreign_keys(conn)
        if row_factory is not _UNSET:
            conn.row_factory = row_factory
        if busy_timeout_ms is not None:
            conn.execute("PRAGMA busy_timeout = " + str(int(busy_timeout_ms)))
        if wal_mode:
            mode_row = conn.execute("PRAGMA journal_mode").fetchone()
            current_mode = str(mode_row[0]).lower() if mode_row else ""
            if current_mode not in ("wal", "memory"):
                conn.execute("PRAGMA journal_mode = WAL")
        if synchronous_normal:
            conn.execute("PRAGMA synchronous = NORMAL")
    except Exception:
        conn.close()
        raise

    if track_request:
        track_connection(conn)
    return conn


def _resolve_sqlite_busy_timeout_ms(busy_timeout_ms: Optional[int] = None) -> int:
    if busy_timeout_ms is not None:
        return max(0, int(busy_timeout_ms))
    return max(1000, int(getattr(config, "SQLITE_BUSY_TIMEOUT_MS", 10000)))


def enable_sqlite_foreign_keys(conn: Any) -> Any:
    """Enable SQLite per-connection foreign key enforcement (`PRAGMA foreign_keys = ON`)."""
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def configure_sqlite_connection(
    conn: sqlite3.Connection,
    busy_timeout_ms: Optional[int] = None,
) -> sqlite3.Connection:
    """
    Configures every SQLite connection with row access, busy_timeout (set before WAL
    so concurrent openers wait on initial mode switch), WAL journal mode, NORMAL
    synchronization, and foreign key enforcement (#1492).
    """
    timeout_ms = int(_resolve_sqlite_busy_timeout_ms(busy_timeout_ms))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = " + str(timeout_ms))
    mode_row = conn.execute("PRAGMA journal_mode").fetchone()
    current_mode = str(mode_row[0]).lower() if mode_row else ""
    if current_mode not in ("wal", "memory"):
        conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    enable_sqlite_foreign_keys(conn)
    return conn


def _is_url_string(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    lower = value.strip().lower()
    return any(lower.startswith(f"{scheme}://") for scheme in POSTGRES_SCHEMES + SQLITE_SCHEMES) or lower.startswith("sqlite:")


def create_connection(db_path: Optional[str] = None) -> Any:
    """
    Creates and configures a new database connection.
    - If `db_path` is a database URL (`postgresql://`, `postgres://`, `sqlite://`), connects using that URL.
    - If `db_path` is omitted (or matches default `config.DATABASE_PATH`) and `DATABASE_URL` / `POSTGRES_URL`
      is configured, connects to PostgreSQL (or SQLite URI) accordingly.
    - Otherwise, opens local SQLite with WAL mode, busy timeout, and foreign keys enabled.
    - Raises DatabaseConnectionError / DatabaseConfigurationError with clear, credential-safe messages
      when a configured connection cannot be established.
    """
    default_db_path = getattr(config, "DATABASE_PATH", None)
    target_path: Any = default_db_path

    # Explicit database URL passed directly to create_connection()
    if db_path and _is_url_string(str(db_path)):
        url_str = str(db_path).strip()
        info = validate_database_url(url_str)
        if info["engine"] == "postgres":
            return connect_postgres(url_str)
        target_path = info["path"]
    else:
        # Check environment/config DATABASE_URL when caller didn't override with an isolated file path
        is_default_target = db_path is None or (
            default_db_path is not None and str(db_path) == str(default_db_path)
        )
        env_url = get_database_url() if is_default_target else None
        if env_url:
            info = validate_database_url(env_url)
            if info["engine"] == "postgres":
                if is_persistent_database_configured():
                    return track_connection(connect_postgres(env_url))
            elif info["engine"] == "sqlite":
                target_path = info["path"]
        elif db_path is not None:
            target_path = db_path

    if target_path is None:
        target_path = "placement_agent.db"

    busy_ms = _resolve_sqlite_busy_timeout_ms()
    connect_timeout = max(float(getattr(config, "SQLITE_CONNECTION_TIMEOUT", 10.0)), busy_ms / 1000.0)
    try:
        try:
            from utils.performance_monitor import MonitoredConnection
            conn = open_sqlite_connection(
                target_path,
                timeout=connect_timeout,
                factory=MonitoredConnection,
            )
        except Exception:
            conn = open_sqlite_connection(
                target_path,
                timeout=connect_timeout,
            )
        return configure_sqlite_connection(conn, busy_timeout_ms=busy_ms)
    except sqlite3.Error as exc:
        raise DatabaseConnectionError(
            f"Failed to connect to SQLite database at '{target_path}': {exc}"
        ) from exc


@contextmanager
def get_connection(
    db_path: Optional[str] = None
) -> Generator[Any, None, None]:
    """
    Context manager that yields an active database connection and guarantees
    cleanup upon exit.
    """
    conn = create_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(
    db_path: Optional[str] = None
) -> Generator[Any, None, None]:
    """
    Context manager that executes statements inside an atomic transaction.
    - Automatically commits on successful completion.
    - Automatically rolls back on any uncaught exception.
    - Yields a cursor for executing queries.
    """
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception as rollback_err:
                logger.warning(f"Error rolling back transaction during cleanup: {rollback_err}")
            logger.debug(f"Transaction rolled back due to error: {e}")
            raise e


def get_db_connection(
    db_path: Optional[str] = None
) -> Any:
    """
    Compatibility helper returning an open database connection (SQLite or PostgreSQL).
    Preserved for callers that manage connection lifecycles directly.
    """
    return create_connection(db_path)


def connect_service_db(
    db_path: Optional[str] = None,
    default_path: Optional[str] = None,
) -> Any:
    """
    Helper for feature services that traditionally define a module-level DB_PATH.
    - When DATABASE_URL points to PostgreSQL and the service DB_PATH has not been
      overridden (e.g., by an isolated unit test), connects to PostgreSQL.
    - Otherwise opens the service's local SQLite file with sqlite3.Row enabled.
    """
    is_overridden = (
        db_path is not None
        and default_path is not None
        and str(db_path) != str(default_path)
    )
    if not is_overridden and is_persistent_database_configured():
        return create_connection(None)

    target = db_path or default_path or getattr(config, "DATABASE_PATH", "placement_agent.db")
    busy_ms = _resolve_sqlite_busy_timeout_ms()
    connect_timeout = max(float(getattr(config, "SQLITE_CONNECTION_TIMEOUT", 10.0)), busy_ms / 1000.0)
    conn = open_sqlite_connection(
        target,
        timeout=connect_timeout,
        ensure_parent_dir=True,
    )
    return configure_sqlite_connection(conn, busy_timeout_ms=busy_ms)


__all__ = [
    "DatabaseConfigurationError",
    "DatabaseConnectionError",
    "configure_sqlite_connection",
    "enable_sqlite_foreign_keys",
    "track_connection",
    "get_tracked_request_connections",
    "close_request_connections",
    "open_sqlite_connection",
    "connect_service_db",
    "create_connection",
    "get_connection",
    "transaction",
    "get_db_connection",
    "get_database_backend_type",
    "is_postgres_connection",
    "is_integrity_error",
    "table_exists",
    "get_table_columns",
    "list_tables",
    "parse_sqlite_url",
    "validate_database_url",
]
