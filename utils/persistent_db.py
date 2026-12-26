"""
Persistent Database Backend Manager & Adapter (utils/persistent_db.py)
======================================================================
Provides a unified interface for persistent server databases (PostgreSQL,
Supabase, Neon, RDS) alongside local SQLite.

Issue #786 & #927: Support PostgreSQL through DATABASE_URL in addition to SQLite.
Allows multi-worker deployments, Docker Compose stacks, and serverless environments
to connect seamlessly to PostgreSQL via `DATABASE_URL` or `POSTGRES_URL` while
preserving zero-configuration SQLite as the default.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
import logging
import re
import sqlite3
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse
import os

logger = logging.getLogger(__name__)

# Supported database URL schemes
POSTGRES_SCHEMES = ("postgresql", "postgres")
SUPPORTED_SCHEMES = POSTGRES_SCHEMES
SQLITE_SCHEMES = ("sqlite",)


class DatabaseConnectionError(RuntimeError):
    """Raised when the configured database cannot be reached or initialized."""


class DatabaseConfigurationError(DatabaseConnectionError):
    """Raised when DATABASE_URL / POSTGRES_URL is malformed or uses an unsupported scheme."""


def get_database_url() -> Optional[str]:
    """
    Retrieves the configured database URL from environment variables.
    Checks DATABASE_URL, POSTGRES_URL, or POSTGRES_PRISMA_URL.
    """
    raw = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("POSTGRES_PRISMA_URL")
        or ""
    ).strip()
    return raw or None


def parse_sqlite_url(url: str) -> str:
    """
    Extracts a filesystem path (or ':memory:') from a sqlite:// URL.
    Raises DatabaseConfigurationError if the URL is malformed.
    """
    raw = (url or "").strip()
    if not raw.lower().startswith("sqlite:"):
        raise DatabaseConfigurationError(
            f"Expected a sqlite:// URL, received scheme '{urlparse(raw).scheme}'."
        )
    if raw.lower() == "sqlite:///:memory:" or raw.lower() == "sqlite://:memory:":
        return ":memory:"
    if raw.startswith("sqlite:////"):
        path = "/" + raw[len("sqlite:////"):]
    elif raw.startswith("sqlite:///"):
        path = raw[len("sqlite:///"):]
    else:
        raise DatabaseConfigurationError(
            "Malformed SQLite DATABASE_URL. Use 'sqlite:///path/to/db.sqlite' or 'sqlite:///:memory:'."
        )
    if not path:
        raise DatabaseConfigurationError(
            "Malformed SQLite DATABASE_URL: missing database file path."
        )
    return unquote(path)


def validate_database_url(url: Optional[str] = None) -> Dict[str, Any]:
    """
    Validates DATABASE_URL if provided and returns parsed connection info.
    Raises DatabaseConfigurationError on unsupported schemes or invalid URLs.
    """
    target_url = (url if url is not None else get_database_url())
    if not target_url or not str(target_url).strip():
        return {"configured": False, "engine": "sqlite", "sanitized_url": "sqlite:///local.db"}

    raw = str(target_url).strip()
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()

    if scheme in SQLITE_SCHEMES:
        db_path = parse_sqlite_url(raw)
        return {
            "configured": True,
            "engine": "sqlite",
            "scheme": scheme,
            "path": db_path,
            "sanitized_url": f"sqlite:///{db_path}",
        }

    if scheme in POSTGRES_SCHEMES:
        if not parsed.hostname:
            raise DatabaseConfigurationError(
                "Invalid PostgreSQL DATABASE_URL: missing hostname. "
                "Expected format: postgresql://user:password@host:5432/dbname"
            )
        return parse_database_url(raw)

    raise DatabaseConfigurationError(
        f"Unsupported database URL scheme '{scheme or 'empty'}'. "
        "Supported schemes are 'postgresql://' (or 'postgres://') and 'sqlite:///'."
    )


def is_persistent_database_configured(url: Optional[str] = None) -> bool:
    """
    Returns True if a PostgreSQL database URL is configured.
    """
    target_url = url if url is not None else get_database_url()
    if not target_url:
        return False
    try:
        parsed = urlparse(str(target_url).strip())
        return parsed.scheme.lower() in POSTGRES_SCHEMES and bool(parsed.hostname)
    except Exception:
        return False


def get_database_backend_type(url: Optional[str] = None) -> str:
    """
    Returns the active database backend type: 'postgres' or 'sqlite'.
    """
    target_url = url if url is not None else get_database_url()
    if target_url:
        info = validate_database_url(target_url)
        return info["engine"]
    return "sqlite"


def parse_database_url(url: Optional[str] = None) -> Dict[str, Any]:
    """
    Parses a database URL into connection parameters.
    Sanitizes password for safe logging and diagnostics.
    """
    target_url = url or get_database_url()
    if not target_url:
        return {
            "configured": False,
            "engine": "sqlite",
            "host": None,
            "port": None,
            "database": None,
            "user": None,
            "sslmode": None,
            "sanitized_url": "sqlite:///local.db",
        }

    try:
        parsed = urlparse(target_url)
        scheme = (parsed.scheme or "").lower()
        if scheme in SQLITE_SCHEMES:
            path = parse_sqlite_url(target_url)
            return {
                "configured": True,
                "engine": "sqlite",
                "scheme": scheme,
                "host": None,
                "port": None,
                "database": path,
                "user": None,
                "sslmode": None,
                "sanitized_url": f"sqlite:///{path}",
            }

        engine = "postgres" if scheme in POSTGRES_SCHEMES else scheme
        port_part = f":{parsed.port}" if parsed.port else ""
        user_part = f"{parsed.username}:***@" if parsed.username else ""
        sanitized = f"{scheme}://{user_part}{parsed.hostname or ''}{port_part}{parsed.path}"

        query_lower = (parsed.query or "").lower()
        if "sslmode=disable" in query_lower:
            sslmode = "disable"
        elif "sslmode=require" in query_lower:
            sslmode = "require"
        else:
            sslmode = "prefer"

        return {
            "configured": True,
            "engine": engine,
            "scheme": scheme,
            "host": parsed.hostname,
            "port": parsed.port or 5432,
            "database": (parsed.path or "").lstrip("/"),
            "user": parsed.username,
            "sslmode": sslmode,
            "sanitized_url": sanitized,
        }
    except Exception as e:
        logger.warning(f"Failed to parse database URL: {e}")
        return {
            "configured": False,
            "engine": "unknown",
            "error": str(e),
            "sanitized_url": "invalid://",
        }


def _read_quoted_literal(sql: str, start: int, quote_char: str) -> int:
    """Returns end index after a single- or double-quoted SQL literal/identifier."""
    n = len(sql)
    i = start + 1
    while i < n:
        if sql[i] == quote_char:
            if i + 1 < n and sql[i + 1] == quote_char:
                i += 2
                continue
            return i + 1
        i += 1
    return n


def _iter_sql_tokens(sql: str):
    """Yields (is_code, text) chunks splitting unquoted SQL code from literals/comments."""
    n = len(sql)
    i = 0
    buf_start = 0

    while i < n:
        ch = sql[i]
        next_ch = sql[i + 1] if i + 1 < n else ""
        if ch in ("'", '"'):
            end = _read_quoted_literal(sql, i, ch)
        elif ch == "-" and next_ch == "-":
            nl = sql.find("\n", i)
            end = n if nl == -1 else nl + 1
        elif ch == "/" and next_ch == "*":
            close = sql.find("*/", i + 2)
            end = n if close == -1 else close + 2
        else:
            i += 1
            continue

        if i > buf_start:
            yield True, sql[buf_start:i]
        yield False, sql[i:end]
        i = end
        buf_start = end

    if buf_start < n:
        yield True, sql[buf_start:n]


def _transform_outside_quotes(sql: str, transform_fn) -> str:
    """Applies `transform_fn` only to SQL segments outside single/double quotes and comments."""
    return "".join(
        transform_fn(text) if is_code else text
        for is_code, text in _iter_sql_tokens(sql)
    )


def convert_sqlite_to_postgres_ddl(sql: str) -> str:
    """
    Converts SQLite DDL schemas to PostgreSQL compatible syntax:
    - Replaces INTEGER/INT PRIMARY KEY AUTOINCREMENT with SERIAL PRIMARY KEY
    - Converts DATETIME to TIMESTAMP and BLOB to BYTEA
    - Strips COLLATE NOCASE and SQLite PRAGMA lines
    """
    lines = [
        line for line in sql.split("\n")
        if not line.strip().upper().startswith("PRAGMA ")
    ]
    cleaned = "\n".join(lines)

    def _rewrite_ddl_segment(segment: str) -> str:
        s = re.sub(
            r"\b(?:INTEGER|INT)\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b",
            "SERIAL PRIMARY KEY",
            segment,
            flags=re.IGNORECASE,
        )
        s = re.sub(r"\bAUTOINCREMENT\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\bCOLLATE\s+NOCASE\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\bDATETIME\b", "TIMESTAMP", s, flags=re.IGNORECASE)
        s = re.sub(r"\bBLOB\b", "BYTEA", s, flags=re.IGNORECASE)
        return s

    return _transform_outside_quotes(cleaned, _rewrite_ddl_segment)


def _rewrite_qmarks_and_percents(sql: str, escape_percent: bool = True) -> str:
    """
    Translates SQLite '?' placeholders outside quotes/comments into '%s' for psycopg,
    and escapes literal '%' characters to '%%' when parameters are bound so psycopg2
    string formatting does not misinterpret LIKE '%...%' patterns.
    """
    out: List[str] = []
    for is_code, text in _iter_sql_tokens(sql):
        if is_code:
            # PostgreSQL placeholder markers already in SQL (for example
            # `... WHERE table_schema = %s`) must remain unchanged.
            segment = re.sub(r"%(?!s\b)", "%%", text) if escape_percent else text
            segment = segment.replace("?", "%s")
        else:
            segment = text.replace("%", "%%") if escape_percent else text
        out.append(segment)
    return "".join(out)


def _rewrite_insert_or_replace(sql: str) -> str:
    """
    Rewrites SQLite `INSERT OR REPLACE INTO table (cols) VALUES (vals)`
    into PostgreSQL `INSERT INTO table (cols) VALUES (vals) ON CONFLICT (id) DO UPDATE SET ...`.
    """
    pattern = re.compile(
        r"^\s*INSERT\s+OR\s+REPLACE\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]+)\)\s*VALUES\s*\((.*)\)\s*;?\s*$",
        flags=re.IGNORECASE | re.DOTALL,
    )
    match = pattern.match(sql)
    if not match:
        return re.sub(r"\bINSERT\s+OR\s+REPLACE\s+INTO\b", "INSERT INTO", sql, flags=re.IGNORECASE)

    table = match.group(1)
    cols_raw = match.group(2)
    vals_raw = match.group(3)
    cols = [c.strip().strip('"') for c in cols_raw.split(",") if c.strip()]
    conflict_col = "id" if "id" in cols else cols[0]
    update_cols = [c for c in cols if c != conflict_col]
    if not update_cols:
        return (
            "INSERT INTO " + table + " (" + cols_raw + ") VALUES (" + vals_raw + ") "
            "ON CONFLICT (" + conflict_col + ") DO NOTHING"
        )
    assignments = ", ".join(c + " = excluded." + c for c in update_cols)
    return (
        "INSERT INTO " + table + " (" + cols_raw + ") VALUES (" + vals_raw + ") "
        "ON CONFLICT (" + conflict_col + ") DO UPDATE SET " + assignments
    )


def translate_sql_for_postgres(sql: str, has_params: bool = False) -> str:
    """
    Adapts SQLite-flavored SQL statements for PostgreSQL execution:
    - Converts DDL statements (`CREATE TABLE/INDEX`, `ALTER TABLE`)
    - Rewrites `sqlite_master` references to `pg_tables`
    - Rewrites `INSERT OR IGNORE` and `INSERT OR REPLACE`
    - Rewrites SQLite `datetime('now', ...)` / `datetime(...)`
    - Converts `?` placeholders to `%s` outside string literals and comments
    """
    stripped = (sql or "").strip()
    upper = stripped.upper()

    if upper.startswith(("CREATE TABLE", "CREATE INDEX", "CREATE UNIQUE INDEX", "ALTER TABLE", "DROP TABLE", "DROP INDEX")):
        sql = convert_sqlite_to_postgres_ddl(sql)

    # Rewrite INSERT OR IGNORE INTO ...
    if re.search(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", sql, flags=re.IGNORECASE):
        sql = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", sql, flags=re.IGNORECASE)
        if "ON CONFLICT" not in sql.upper():
            sql = sql.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"

    # Rewrite INSERT OR REPLACE INTO ...
    if re.search(r"\bINSERT\s+OR\s+REPLACE\s+INTO\b", sql, flags=re.IGNORECASE):
        sql = _rewrite_insert_or_replace(sql)

    # Rewrite sqlite_master introspection queries
    if "sqlite_master" in sql.lower():
        sql = re.sub(
            r"\bFROM\s+sqlite_master\b",
            "FROM (SELECT tablename AS name, 'table' AS type FROM pg_tables WHERE schemaname = 'public') AS sqlite_master",
            sql,
            flags=re.IGNORECASE,
        )

    # Rewrite SQLite datetime('now', '-N unit') -> (CURRENT_TIMESTAMP - INTERVAL 'N unit')
    sql = re.sub(
        r"datetime\(\s*'now'\s*,\s*'([+-]?\d+\s+(?:second|seconds|minute|minutes|hour|hours|day|days|month|months|year|years))'\s*\)",
        lambda m: (
            f"(CURRENT_TIMESTAMP - INTERVAL '{m.group(1).lstrip('-+').strip()}')"
            if m.group(1).strip().startswith("-")
            else f"(CURRENT_TIMESTAMP + INTERVAL '{m.group(1).lstrip('+').strip()}')"
        ),
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(r"datetime\(\s*'now'\s*\)", "CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bdatetime\(\s*([^,)]+)\s*\)", r"CAST(\1 AS TIMESTAMP)", sql, flags=re.IGNORECASE)

    return _rewrite_qmarks_and_percents(sql, escape_percent=has_params)


def split_sql_statements(script: str) -> List[str]:
    """Splits a SQL script on semicolons outside quotes and comments."""
    statements: List[str] = []
    current: List[str] = []

    for is_code, text in _iter_sql_tokens(script):
        if not is_code:
            current.append(text)
            continue
        parts = text.split(";")
        current.append(parts[0])
        for part in parts[1:]:
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = [part]

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


class RowDict(dict):
    """
    Provides both dictionary item access and integer index access to mimic sqlite3.Row.
    """

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)

    def get(self, key, default=None):
        if isinstance(key, int):
            try:
                return list(self.values())[key]
            except IndexError:
                return default
        return super().get(key, default)


def _normalize_pg_value(val: Any) -> Any:
    """Normalizes PostgreSQL native types (datetime, date, Decimal) to match SQLite expectations."""
    if isinstance(val, dt.datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, dt.date):
        return val.isoformat()
    if isinstance(val, Decimal):
        exp = val.as_tuple().exponent
        if isinstance(exp, int) and exp >= 0:
            return int(val)
        return float(val)
    return val


class PostgresCursorWrapper:
    """
    Wraps a psycopg2/psycopg cursor to provide a sqlite3.Cursor-compatible API:
    - Adapts '?' placeholders to '%s' and handles SQLite idioms.
    - Provides dictionary-like and positional row access via RowDict.
    - Supports iteration, executescript(), PRAGMA emulation, and lastrowid.
    """

    def __init__(self, raw_cursor, raw_conn=None):
        self._cursor = raw_cursor
        self._raw_conn = raw_conn
        self._synthetic_rows: Optional[List[RowDict]] = None
        self._synthetic_idx: int = 0
        self._last_was_insert: bool = False
        self._cached_lastrowid: Optional[int] = None

    @property
    def description(self):
        return self._cursor.description

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        if self._cached_lastrowid is not None:
            return self._cached_lastrowid
        try:
            raw_id = getattr(self._cursor, "lastrowid", None)
            if raw_id:
                return raw_id
        except Exception:
            pass
        if self._last_was_insert and self._raw_conn is not None:
            sp_name = "_pg_lastval_probe"
            try:
                probe = self._raw_conn.cursor()
                probe.execute("SAVEPOINT " + sp_name)
                probe.execute("SELECT LASTVAL()")
                row = probe.fetchone()
                probe.execute("RELEASE SAVEPOINT " + sp_name)
                probe.close()
                if row and row[0] is not None:
                    self._cached_lastrowid = int(row[0])
                    return self._cached_lastrowid
            except Exception:
                try:
                    probe = self._raw_conn.cursor()
                    probe.execute("ROLLBACK TO SAVEPOINT " + sp_name)
                    probe.execute("RELEASE SAVEPOINT " + sp_name)
                    probe.close()
                except Exception:
                    pass
        return None

    def _convert_query(self, query: str, has_params: bool = True) -> str:
        """Translates ? placeholders to %s for PostgreSQL (and adapts SQLite idioms)."""
        return translate_sql_for_postgres(query, has_params=has_params)

    def _handle_pragma(self, stripped_sql: str) -> bool:
        """Emulates or safely ignores SQLite PRAGMA commands on PostgreSQL."""
        upper = stripped_sql.upper()
        table_info_match = re.match(
            r'^PRAGMA\s+table_info\(\s*["\']?([A-Za-z_][A-Za-z0-9_]*)["\']?\s*\)\s*;?$',
            stripped_sql,
            flags=re.IGNORECASE,
        )
        if table_info_match:
            table_name = table_info_match.group(1).lower()
            self._synthetic_rows = None
            self._cursor.execute(
                """
                SELECT
                    (ordinal_position - 1) AS cid,
                    column_name AS name,
                    data_type AS type,
                    CASE WHEN is_nullable = 'NO' THEN 1 ELSE 0 END AS notnull,
                    column_default AS dflt_value,
                    0 AS pk
                FROM information_schema.columns
                WHERE table_schema = 'public' AND LOWER(table_name) = %s
                ORDER BY ordinal_position
                """,
                (table_name,),
            )
            return True

        if "INTEGRITY_CHECK" in upper:
            self._cursor.execute("SELECT 1")
            self._cursor.fetchone()
            self._synthetic_rows = [RowDict({"integrity_check": "ok"})]
            self._synthetic_idx = 0
            return True

        if "JOURNAL_MODE" in upper:
            self._synthetic_rows = [RowDict({"journal_mode": "postgres"})]
            self._synthetic_idx = 0
            return True

        # No-op SQLite pragmas (foreign_keys, busy_timeout, synchronous, etc.)
        self._synthetic_rows = []
        self._synthetic_idx = 0
        return True

    def execute(self, query: str, params: Optional[Any] = None):
        self._synthetic_rows = None
        self._synthetic_idx = 0
        self._cached_lastrowid = None
        stripped = (query or "").strip()
        self._last_was_insert = stripped.upper().startswith("INSERT")

        if stripped.upper().startswith("PRAGMA "):
            self._handle_pragma(stripped)
            return self

        has_params = params is not None
        pg_query = self._convert_query(query, has_params=has_params)
        if params is None:
            self._cursor.execute(pg_query)
        elif isinstance(params, (list, tuple, dict)):
            self._cursor.execute(pg_query, params)
        else:
            self._cursor.execute(pg_query, (params,))
        return self

    def executemany(self, query: str, seq_of_params):
        self._synthetic_rows = None
        self._synthetic_idx = 0
        self._cached_lastrowid = None
        self._last_was_insert = False
        pg_query = self._convert_query(query, has_params=True)
        self._cursor.executemany(pg_query, seq_of_params)
        return self

    def executescript(self, sql_script: str):
        for stmt in split_sql_statements(sql_script):
            upper = stmt.strip().upper()
            if upper in ("BEGIN", "BEGIN TRANSACTION", "COMMIT", "END", "END TRANSACTION"):
                continue
            self.execute(stmt)
        return self

    def fetchone(self):
        if self._synthetic_rows is not None:
            if self._synthetic_idx >= len(self._synthetic_rows):
                return None
            row = self._synthetic_rows[self._synthetic_idx]
            self._synthetic_idx += 1
            return row
        row = self._cursor.fetchone()
        if row is None:
            return None
        return self._wrap_row(row)

    def fetchall(self):
        if self._synthetic_rows is not None:
            remaining = self._synthetic_rows[self._synthetic_idx:]
            self._synthetic_idx = len(self._synthetic_rows)
            return list(remaining)
        rows = self._cursor.fetchall()
        return [self._wrap_row(r) for r in rows]

    def fetchmany(self, size=None):
        if self._synthetic_rows is not None:
            if size is None:
                size = 1
            chunk = self._synthetic_rows[self._synthetic_idx:self._synthetic_idx + size]
            self._synthetic_idx += len(chunk)
            return list(chunk)
        rows = self._cursor.fetchmany(size) if size is not None else self._cursor.fetchmany()
        return [self._wrap_row(r) for r in rows]

    def __iter__(self):
        return iter(self.fetchall())

    def _wrap_row(self, row):
        if not self._cursor.description:
            return row
        colnames = [col[0] for col in self._cursor.description]
        if isinstance(row, dict):
            return RowDict({k: _normalize_pg_value(v) for k, v in row.items()})
        return RowDict({k: _normalize_pg_value(v) for k, v in zip(colnames, row)})

    def close(self):
        self._cursor.close()


class PostgresConnectionWrapper:
    """
    Wraps a psycopg2 or psycopg connection to provide a unified interface
    matching sqlite3.Connection and dict-like row access.
    """

    def __init__(self, raw_conn):
        self._conn = raw_conn
        self.row_factory = None
        self._closed = False

    @property
    def is_postgres(self) -> bool:
        return True

    def cursor(self):
        return PostgresCursorWrapper(self._conn.cursor(), raw_conn=self._conn)

    def execute(self, sql: str, params: Optional[Any] = None):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def executemany(self, sql: str, seq_of_params):
        cur = self.cursor()
        cur.executemany(sql, seq_of_params)
        return cur

    def executescript(self, sql_script: str):
        cur = self.cursor()
        cur.executescript(sql_script)
        return cur

    def commit(self):
        if not self._closed:
            self._conn.commit()

    def rollback(self):
        if not self._closed:
            self._conn.rollback()

    def close(self):
        if not self._closed:
            self._closed = True
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type:
                self.rollback()
            else:
                self.commit()
        finally:
            self.close()


def connect_postgres(db_url: Optional[str] = None, connect_timeout: int = 10) -> PostgresConnectionWrapper:
    """
    Connects to a PostgreSQL database using DATABASE_URL / POSTGRES_URL.
    Always produces clear, sanitized error messages without leaking credentials.
    """
    target_url = (db_url or get_database_url() or "").strip()
    if not target_url:
        raise DatabaseConfigurationError(
            "PostgreSQL connection requested, but DATABASE_URL is not configured."
        )

    parsed_info = validate_database_url(target_url)
    if parsed_info.get("engine") != "postgres":
        raise DatabaseConfigurationError(
            f"Expected a PostgreSQL URL, got engine '{parsed_info.get('engine')}'."
        )
    sanitized = parsed_info.get("sanitized_url", "postgresql://***")

    driver = None
    driver_name = ""
    try:
        import psycopg  # type: ignore
        driver = psycopg
        driver_name = "psycopg"
    except ImportError:
        try:
            import psycopg2  # type: ignore
            driver = psycopg2
            driver_name = "psycopg2"
        except ImportError as imp_err:
            raise DatabaseConnectionError(
                f"PostgreSQL URL configured ({sanitized}), but no PostgreSQL driver is installed. "
                "Install 'psycopg2-binary' or 'psycopg[binary]' (e.g., pip install psycopg2-binary)."
            ) from imp_err

    try:
        kwargs: Dict[str, Any] = {}
        if "connect_timeout" not in target_url.lower():
            kwargs["connect_timeout"] = connect_timeout
        raw_conn = driver.connect(target_url, **kwargs)
        return PostgresConnectionWrapper(raw_conn)
    except Exception as conn_err:
        raise DatabaseConnectionError(
            f"Failed to connect to PostgreSQL ({driver_name}) at {sanitized}: {conn_err}. "
            "Verify DATABASE_URL host, port, credentials, database name, and server availability."
        ) from conn_err


def is_postgres_connection(conn_or_cursor: Any) -> bool:
    """Returns True if the connection or cursor targets PostgreSQL."""
    if isinstance(conn_or_cursor, (PostgresConnectionWrapper, PostgresCursorWrapper)):
        return True
    if getattr(conn_or_cursor, "is_postgres", False):
        return True
    return False


def is_integrity_error(exc: Exception) -> bool:
    """Returns True for unique/constraint/FK IntegrityError on either SQLite or PostgreSQL."""
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    cls_names = {c.__name__ for c in type(exc).__mro__}
    if "IntegrityError" in cls_names or "UniqueViolation" in cls_names or "ForeignKeyViolation" in cls_names:
        return True
    sqlstate = getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)
    return isinstance(sqlstate, str) and sqlstate.startswith("23")


def table_exists(cursor: Any, table_name: str) -> bool:
    """Backend-agnostic check for whether a table exists."""
    if is_postgres_connection(cursor):
        cursor.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND LOWER(table_name) = %s",
            ("public", table_name.lower()),
        )
    else:
        cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
            (table_name,),
        )
    return cursor.fetchone() is not None


def get_table_columns(cursor: Any, table_name: str) -> List[str]:
    """Backend-agnostic list of column names for a table."""
    if is_postgres_connection(cursor):
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = %s AND LOWER(table_name) = %s
            ORDER BY ordinal_position
            """,
            ("public", table_name.lower()),
        )
        return [row[0] for row in cursor.fetchall()]

    from utils.sql_safety import build_pragma_table_info_sql

    cursor.execute(build_pragma_table_info_sql(table_name))
    return [row[1] for row in cursor.fetchall()]


def list_tables(cursor: Any) -> List[str]:
    """Backend-agnostic list of non-system user tables."""
    if is_postgres_connection(cursor):
        cursor.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        )
    else:
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    return [row[0] for row in cursor.fetchall()]


def get_persistence_status() -> Dict[str, Any]:
    """
    Returns diagnostics regarding database persistence, backend engine, and configuration.
    Useful for health checks, UI notices, and deployment status dashboards (#786, #2078).
    """
    is_serverless = (
        os.getenv("VERCEL") == "1"
        or os.getenv("AWS_LAMBDA_FUNCTION_NAME") is not None
        or os.getenv("NETLIFY") is not None
        or os.getenv("SERVERLESS", "").strip().lower() in ("1", "true", "yes")
    )
    is_persistent = is_persistent_database_configured()
    try:
        backend = get_database_backend_type()
    except DatabaseConfigurationError:
        backend = "invalid"
    parsed_info = parse_database_url()

    status = {
        "is_serverless": is_serverless,
        "backend": backend,
        "is_persistent": is_persistent,
        "ephemeral_notice": None,
        "warning": None,
        "recommended_mode": "stateless_preview" if (is_serverless and not is_persistent) else "persistent",
        "storage_mode": (
            "ephemeral_sqlite"
            if (is_serverless and not is_persistent)
            else ("persistent_postgres" if is_persistent else "local_sqlite")
        ),
        "details": parsed_info,
    }

    if is_serverless and not is_persistent:
        warning_msg = (
            "Application is running in a serverless environment with ephemeral SQLite in /tmp. "
            "Data will be lost on container restart. Configure DATABASE_URL or POSTGRES_URL for persistence."
        )
        status["warning"] = warning_msg
        status["ephemeral_notice"] = (
            "Preview / Serverless Temporary Mode: database records and uploaded files use ephemeral "
            "temporary storage on this instance and may reset between visits. Download your PDF/JSON reports "
            "locally, or deploy with DATABASE_URL (PostgreSQL) or a persistent host."
        )
    elif backend == "invalid":
        status["warning"] = "Configured database URL is invalid; falling back to temporary local storage."
        status["ephemeral_notice"] = status["warning"]
    return status
