import json
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
from db.connection import open_sqlite_connection

MAX_QUERY_LENGTH = 4000
MAX_RESULT_ROWS = 200
DEFAULT_TIMEOUT_SECONDS = 0.5
VM_INSTRUCTIONS_PER_CHECK = 1000

# Forbidden SQL statements / keywords outside string literals
FORBIDDEN_SQL_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "REPLACE",
        "TRUNCATE",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "VACUUM",
        "REINDEX",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "RELEASE",
        "GRANT",
        "REVOKE",
        "LOAD_EXTENSION",
    }
)

# SQLite authorizer action codes permitted during read-only query execution
ALLOWED_AUTHORIZER_ACTIONS = frozenset(
    {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        getattr(sqlite3, "SQLITE_RECURSIVE", 33),
    }
)


class SQLSandboxError(Exception):
    """Raised when user SQL fails read-only AST/keyword validation or times out."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_sql_challenges(dataset_path: Optional[str] = None) -> List[Dict[str, Any]]:
    path = dataset_path or os.path.join("data", "sql_interview_challenges.json")
    if not os.path.exists(path):
        raise SQLSandboxError(
            f"SQL interview challenge dataset not found at '{path}'.",
            status_code=500,
        )
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("challenges", [])


def get_sql_challenge(
    challenge_id: str,
    dataset_path: Optional[str] = None,
) -> Dict[str, Any]:
    clean_id = (challenge_id or "second_highest_salary").strip().lower()
    challenges = load_sql_challenges(dataset_path)
    for ch in challenges:
        if ch["id"] == clean_id:
            return ch
    raise SQLSandboxError(
        f"Unknown SQL challenge '{challenge_id}'. "
        f"Available challenges: {', '.join(c['id'] for c in challenges)}.",
        status_code=404,
    )


def _strip_sql_comments_and_literals(sql_text: str) -> str:
    """
    Strips `--` line comments, `/* ... */` block comments, and single/double-quoted
    string literals so lexical token inspection accurately inspects SQL keywords
    and statement separators without false positives on string values.
    """
    out: List[str] = []
    i = 0
    n = len(sql_text)

    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        # Line comment `-- ...`
        if ch == "-" and nxt == "-":
            i += 2
            while i < n and sql_text[i] != "\n":
                i += 1
            out.append(" ")
            continue

        # Block comment `/* ... */`
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (sql_text[i] == "*" and sql_text[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue

        # Single-quoted string literal `'...'`
        if ch == "'":
            i += 1
            while i < n:
                if sql_text[i] == "'" and i + 1 < n and sql_text[i + 1] == "'":
                    i += 2
                    continue
                if sql_text[i] == "'":
                    i += 1
                    break
                i += 1
            out.append(" __STR__ ")
            continue

        # Double-quoted identifier/literal `"..."`
        if ch == '"':
            i += 1
            while i < n:
                if sql_text[i] == '"' and i + 1 < n and sql_text[i + 1] == '"':
                    i += 2
                    continue
                if sql_text[i] == '"':
                    i += 1
                    break
                i += 1
            out.append(" __IDENT__ ")
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def validate_readonly_select_sql(raw_sql: str) -> str:
    """
    Enforces strict single-statement read-only `SELECT` (or `WITH ... SELECT`) rules:
      1. Rejects empty or oversized queries (> 4000 chars).
      2. Strips comments and string literals, then rejects any multi-statement `;`
         chaining (allows a single optional trailing semicolon).
      3. Verifies the root statement keyword is `SELECT` or `WITH`.
      4. Blocks every DDL/DML/PRAGMA/transaction/extension keyword (`INSERT`, `UPDATE`,
         `DELETE`, `DROP`, `ALTER`, `CREATE`, `ATTACH`, `PRAGMA`, `VACUUM`, etc.).
    """
    if not isinstance(raw_sql, str) or not raw_sql.strip():
        raise SQLSandboxError("Please enter a SQL SELECT query to execute.")

    if len(raw_sql) > MAX_QUERY_LENGTH:
        raise SQLSandboxError(
            f"SQL query exceeds maximum allowed length of {MAX_QUERY_LENGTH} characters."
        )

    stripped_skeleton = _strip_sql_comments_and_literals(raw_sql).strip()
    if not stripped_skeleton:
        raise SQLSandboxError("SQL query contains only comments; please enter a SELECT statement.")

    # Allow at most one trailing semicolon; forbid chaining multiple statements
    without_trailing_semi = stripped_skeleton.rstrip(";").strip()
    if ";" in without_trailing_semi:
        raise SQLSandboxError(
            "Multiple SQL statements are not allowed. Submit a single SELECT query."
        )

    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", without_trailing_semi)
    if not tokens:
        raise SQLSandboxError("Invalid SQL syntax.")

    first_keyword = tokens[0].upper()
    if first_keyword not in ("SELECT", "WITH"):
        raise SQLSandboxError(
            f"Read-only sandbox violation: statements starting with '{first_keyword}' are blocked. "
            "Only SELECT (or WITH ... SELECT) queries are permitted."
        )

    upper_tokens = {tok.upper() for tok in tokens}
    blocked_found = sorted(upper_tokens.intersection(FORBIDDEN_SQL_KEYWORDS))
    if blocked_found:
        raise SQLSandboxError(
            f"Read-only sandbox violation: forbidden keyword(s) detected: {', '.join(blocked_found)}."
        )

    if "SELECT" not in upper_tokens:
        raise SQLSandboxError("Query must contain a SELECT clause.")

    return raw_sql.strip().rstrip(";").strip()


def _readonly_sqlite_authorizer(
    action_code: int,
    arg1: Optional[str],
    arg2: Optional[str],
    db_name: Optional[str],
    trigger_name: Optional[str],
) -> int:
    if action_code in ALLOWED_AUTHORIZER_ACTIONS:
        if action_code == sqlite3.SQLITE_FUNCTION:
            fn_name = (arg2 or "").lower()
            if fn_name in ("load_extension", "sqlite_version", "sqlite_source_id"):
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _execute_in_isolated_memory_db(
    setup_sql: List[str],
    query_sql: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> Tuple[List[str], List[List[Any]], float]:
    """
    Creates a brand-new `:memory:` SQLite database, seeds the challenge schema,
    locks the connection into read-only mode (`PRAGMA query_only = ON` +
    `set_authorizer`), enforces a VM instruction & wall-clock timeout via
    `set_progress_handler`, and returns `(columns, rows, elapsed_ms)`.
    """
    conn = open_sqlite_connection(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        for ddl_or_seed in setup_sql:
            conn.execute(ddl_or_seed)
        conn.commit()

        # Engage strict read-only protections before running user SQL
        conn.execute("PRAGMA query_only = ON;")
        conn.set_authorizer(_readonly_sqlite_authorizer)

        deadline = time.monotonic() + max(0.05, float(timeout_seconds))

        def _progress_timeout_guard() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn.set_progress_handler(_progress_timeout_guard, VM_INSTRUCTIONS_PER_CHECK)

        started = time.perf_counter()
        try:
            cursor = conn.execute(query_sql)
            raw_rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
        except sqlite3.OperationalError as exc:
            err_msg = str(exc).lower()
            if "interrupted" in err_msg:
                raise SQLSandboxError(
                    f"Query execution timed out after {int(timeout_seconds * 1000)}ms. "
                    "Check for missing JOIN predicates or infinite recursive CTEs."
                ) from exc
            if "not authorized" in err_msg or "attempt to write" in err_msg:
                raise SQLSandboxError(
                    "Read-only sandbox violation: write or schema operations are blocked."
                ) from exc
            raise SQLSandboxError(f"SQLite execution error: {exc}") from exc
        except sqlite3.DatabaseError as exc:
            raise SQLSandboxError(f"SQLite error: {exc}") from exc
        finally:
            conn.set_progress_handler(None, 0)
            conn.set_authorizer(None)

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        if len(raw_rows) > MAX_RESULT_ROWS:
            raise SQLSandboxError(
                f"Query returned more than {MAX_RESULT_ROWS} rows; add a LIMIT or tighter filter."
            )

        columns = [desc[0] for desc in (cursor.description or [])]
        rows = [[val for val in r] for r in raw_rows]
        return columns, rows, elapsed_ms
    finally:
        conn.close()


def _normalize_cell_value(val: Any) -> Any:
    if isinstance(val, float):
        return round(val, 4)
    return val


def _compare_result_sets(
    actual_cols: List[str],
    actual_rows: List[List[Any]],
    expected_cols: List[str],
    expected_rows: List[List[Any]],
    order_sensitive: bool = True,
) -> Tuple[bool, str]:
    norm_actual_cols = [c.strip().lower() for c in actual_cols]
    norm_expected_cols = [c.strip().lower() for c in expected_cols]

    if norm_actual_cols != norm_expected_cols:
        return (
            False,
            f"Column mismatch: expected {expected_cols}, but your query returned {actual_cols}.",
        )

    if len(actual_rows) != len(expected_rows):
        return (
            False,
            f"Row count mismatch: expected {len(expected_rows)} row(s), but your query returned {len(actual_rows)} row(s).",
        )

    norm_actual = [
        tuple(_normalize_cell_value(cell) for cell in row) for row in actual_rows
    ]
    norm_expected = [
        tuple(_normalize_cell_value(cell) for cell in row) for row in expected_rows
    ]

    if order_sensitive:
        if norm_actual != norm_expected:
            return (
                False,
                "Row values or ordering did not match the expected output.",
            )
    else:
        if sorted(norm_actual, key=str) != sorted(norm_expected, key=str):
            return (
                False,
                "Row values did not match the expected output.",
            )

    return True, "All test assertions passed! Output matches expected schema and rows."


def execute_sql_challenge_submission(
    challenge_id: str,
    user_sql: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    dataset_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validates and runs a candidate's SQL query in an isolated `:memory:` SQLite
    sandbox, runs the challenge's canonical reference query in a separate `:memory:`
    instance, and returns side-by-side expected vs. actual tables plus pass/fail assertions.
    """
    challenge = get_sql_challenge(challenge_id, dataset_path=dataset_path)
    clean_user_sql = validate_readonly_select_sql(user_sql)

    setup_sql = challenge.get("setup_sql") or []
    ref_sql = validate_readonly_select_sql(challenge["reference_solution"])

    expected_cols, expected_rows, _ = _execute_in_isolated_memory_db(
        setup_sql=setup_sql,
        query_sql=ref_sql,
        timeout_seconds=timeout_seconds,
    )

    actual_cols, actual_rows, elapsed_ms = _execute_in_isolated_memory_db(
        setup_sql=setup_sql,
        query_sql=clean_user_sql,
        timeout_seconds=timeout_seconds,
    )

    passed, assertion_message = _compare_result_sets(
        actual_cols=actual_cols,
        actual_rows=actual_rows,
        expected_cols=expected_cols,
        expected_rows=expected_rows,
        order_sensitive=bool(challenge.get("order_sensitive", True)),
    )

    return {
        "challenge_id": challenge["id"],
        "title": challenge["title"],
        "passed": passed,
        "assertion_message": assertion_message,
        "execution_time_ms": elapsed_ms,
        "actual": {
            "columns": actual_cols,
            "rows": actual_rows,
            "row_count": len(actual_rows),
        },
        "expected": {
            "columns": expected_cols,
            "rows": expected_rows,
            "row_count": len(expected_rows),
        },
    }
