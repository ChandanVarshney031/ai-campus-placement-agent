import json
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional
from db.connection import open_sqlite_connection


class SqlIndexLabError(Exception):
    """Raised when SQL index lab scenario lookup or DDL input fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_sql_index_scenarios(dataset_path: Optional[str] = None) -> List[Dict[str, Any]]:
    path = dataset_path or os.path.join("data", "sql_index_scenarios.json")
    if not os.path.exists(path):
        raise SqlIndexLabError(
            f"SQL index scenarios dataset not found at '{path}'.",
            status_code=500,
        )
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("scenarios", [])


def get_sql_index_scenario(
    scenario_id: str,
    dataset_path: Optional[str] = None,
) -> Dict[str, Any]:
    clean_id = (scenario_id or "composite_equality_range").strip().lower()
    scenarios = load_sql_index_scenarios(dataset_path)
    for sc in scenarios:
        if sc["id"] == clean_id:
            return sc
    raise SqlIndexLabError(
        f"Unknown SQL index scenario '{scenario_id}'. "
        f"Valid options: {', '.join(s['id'] for s in scenarios)}.",
        status_code=404,
    )


def validate_create_index_ddl(raw_ddl: str) -> List[str]:
    """
    Validates that user-submitted SQL consists exclusively of safe
    `CREATE [UNIQUE] INDEX` statement(s) with no dangerous DDL/DML/PRAGMA tokens.
    """
    cleaned = (raw_ddl or "").strip()
    if not cleaned:
        raise SqlIndexLabError(
            "Please enter a `CREATE INDEX` statement (e.g., `CREATE INDEX idx_name ON table(col);`)."
        )

    if len(cleaned) > 600:
        raise SqlIndexLabError("Index DDL exceeds maximum allowed length of 600 characters.")

    if "--" in cleaned or "/*" in cleaned:
        raise SqlIndexLabError("SQL comments (`--` or `/* */`) are not allowed in index DDL.")

    forbidden_keywords = (
        r"\b(?:DROP|ALTER|DELETE|INSERT|UPDATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM|SELECT|UNION)\b"
    )
    if re.search(forbidden_keywords, cleaned, flags=re.IGNORECASE):
        raise SqlIndexLabError(
            "Only `CREATE [UNIQUE] INDEX` statements are permitted in the index-tuning workbench."
        )

    statements = [s.strip() for s in cleaned.split(";") if s.strip()]
    if not statements or len(statements) > 3:
        raise SqlIndexLabError("Provide between 1 and 3 `CREATE INDEX` statements.")

    create_index_regex = re.compile(
        r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?"
        r"[A-Za-z_][A-Za-z0-9_]*\s+ON\s+[A-Za-z_][A-Za-z0-9_]*\s*\([^;]+\)$",
        flags=re.IGNORECASE,
    )

    validated: List[str] = []
    for stmt in statements:
        if not create_index_regex.match(stmt):
            raise SqlIndexLabError(
                f"Invalid `CREATE INDEX` syntax: `{stmt}`. Expected `CREATE INDEX <name> ON <table>(<columns>);`."
            )
        validated.append(f"{stmt};")

    return validated


def _build_seeded_memory_db(scenario: Dict[str, Any]) -> sqlite3.Connection:
    conn = open_sqlite_connection(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(scenario["schema_sql"])

    sid = scenario["id"]
    seed_cfg = scenario.get("seed_config", {})
    n = int(seed_cfg.get("row_count", 2000))

    if sid == "composite_equality_range":
        statuses = ("APPLIED", "SHORTLISTED", "REJECTED", "WAITLISTED")
        branches = ("CSE", "IT", "AI_DS", "ECE")
        rows = [
            (
                i,
                f"2026CS{i:04d}",
                branches[i % len(branches)],
                statuses[i % len(statuses)],
                round(6.0 + ((i * 37) % 400) / 100.0, 2),
            )
            for i in range(1, n + 1)
        ]
        conn.executemany("INSERT INTO students VALUES (?, ?, ?, ?, ?)", rows)

    elif sid == "covering_index_lookup":
        rows = [
            (i, (i % 60) + 1, f"candidate{i}@campus.edu", f"2026-12-0{(i % 9) + 1}T10:00:00Z")
            for i in range(1, n + 1)
        ]
        conn.executemany("INSERT INTO drive_registrations VALUES (?, ?, ?, ?)", rows)

    elif sid == "foreign_key_join_index":
        comp_rows = [(c, f"Company_{c}", "Tier-1" if c % 3 == 0 else "Core") for c in range(1, 51)]
        conn.executemany("INSERT INTO companies VALUES (?, ?, ?)", comp_rows)
        verdicts = ("Selected", "Waitlisted", "Not Selected")
        app_rows = [
            (i, (i % 50) + 1, 1000 + i, verdicts[i % len(verdicts)])
            for i in range(1, n + 1)
        ]
        conn.executemany("INSERT INTO applications VALUES (?, ?, ?, ?)", app_rows)

    elif sid == "eliminate_temp_btree_order_by":
        depts = ("CSE", "IT", "ECE", "MECH")
        rows = [
            (i, depts[i % len(depts)], (i * 73) % 1000, f"coder_{i}")
            for i in range(1, n + 1)
        ]
        conn.executemany("INSERT INTO leaderboard VALUES (?, ?, ?, ?)", rows)

    elif sid == "sargable_expression_index":
        rows = [
            (i, f"Student{i}@Pune.Edu" if i != 42 else "Aditya@Pune.Edu", "student")
            for i in range(1, n + 1)
        ]
        conn.executemany("INSERT INTO users VALUES (?, ?, ?)", rows)

    conn.commit()
    return conn


def _inspect_query_plan(conn: sqlite3.Connection, target_query: str) -> Dict[str, Any]:
    plan_rows = conn.execute("EXPLAIN QUERY PLAN " + str(target_query)).fetchall()
    steps: List[Dict[str, Any]] = []
    details_joined: List[str] = []

    for r in plan_rows:
        detail = str(r[3])
        details_joined.append(detail)
        op_type = "OTHER"
        if "USING COVERING INDEX" in detail.upper():
            op_type = "SEARCH USING COVERING INDEX"
        elif "USING INDEX" in detail.upper():
            op_type = "SEARCH USING INDEX"
        elif "SEARCH" in detail.upper():
            op_type = "SEARCH"
        elif "SCAN" in detail.upper():
            op_type = "SCAN"
        elif "TEMP B-TREE" in detail.upper():
            op_type = "USE TEMP B-TREE"

        steps.append(
            {
                "id": int(r[0]),
                "parent": int(r[1]),
                "detail": detail,
                "operation_type": op_type,
            }
        )

    combined = " | ".join(details_joined).upper()
    has_scan = "SCAN " in combined and "USING INDEX" not in combined and "USING COVERING INDEX" not in combined
    uses_covering_index = "USING COVERING INDEX" in combined
    uses_index = ("USING INDEX" in combined) or uses_covering_index
    uses_temp_btree = "TEMP B-TREE" in combined

    t0 = time.perf_counter()
    returned_rows = conn.execute(target_query).fetchall()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    return {
        "steps": steps,
        "has_full_scan": has_scan,
        "uses_index": uses_index,
        "uses_covering_index": uses_covering_index,
        "uses_temp_btree": uses_temp_btree,
        "returned_row_count": len(returned_rows),
        "execution_ms": elapsed_ms,
    }


def evaluate_sql_index_solution(
    scenario_id: str,
    index_ddl: str,
    dataset_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Runs an isolated `:memory:` SQLite `EXPLAIN QUERY PLAN` comparison before and
    after applying the student's `CREATE INDEX` statement(s), verifying whether
    full table `SCAN` (or `USE TEMP B-TREE`) transitions into `SEARCH USING INDEX`.
    """
    scenario = get_sql_index_scenario(scenario_id, dataset_path=dataset_path)
    validated_stmts = validate_create_index_ddl(index_ddl)
    target_query = scenario["target_query"]

    conn = _build_seeded_memory_db(scenario)
    try:
        before_plan = _inspect_query_plan(conn, target_query)

        for stmt in validated_stmts:
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError as exc:
                raise SqlIndexLabError(f"SQLite rejected index DDL: {exc}") from exc

        conn.execute("ANALYZE;")
        after_plan = _inspect_query_plan(conn, target_query)
    finally:
        conn.close()

    improved_to_index = (not before_plan["uses_index"]) and after_plan["uses_index"]
    eliminated_temp_sort = before_plan["uses_temp_btree"] and (not after_plan["uses_temp_btree"])

    # For covering index or temp-sort scenarios, verify optimal elimination as well
    sid = scenario["id"]
    if sid == "covering_index_lookup":
        optimal = after_plan["uses_covering_index"]
    elif sid == "eliminate_temp_btree_order_by":
        optimal = after_plan["uses_index"] and (not after_plan["uses_temp_btree"])
    else:
        optimal = after_plan["uses_index"] and (not after_plan["has_full_scan"])

    if optimal:
        verdict_badge = "OPTIMAL INDEX — Full Table Scan Eliminated"
        feedback = (
            "Query execution transitioned cleanly to an indexed B-Tree lookup (`SEARCH USING "
            + ("COVERING INDEX" if after_plan["uses_covering_index"] else "INDEX")
            + "`)."
        )
    elif after_plan["uses_index"]:
        verdict_badge = "PARTIAL IMPROVEMENT — Index Used, Suboptimal Coverage/Sort"
        feedback = (
            "SQLite uses your index, but either a table row lookup or `TEMP B-TREE` sort remains. "
            "Compare your index column list against the canonical index below."
        )
    else:
        verdict_badge = "NO INDEX SEEK — Query Still Performs Full Table SCAN"
        feedback = (
            "SQLite's query planner could not use your index for the `WHERE`/`ORDER BY` predicates. "
            "Check column order or expression matching."
        )

    return {
        "scenario_id": scenario["id"],
        "title": scenario["title"],
        "target_query": target_query,
        "submitted_ddl": "\n".join(validated_stmts),
        "canonical_index_sql": scenario["canonical_index_sql"],
        "optimal": optimal,
        "improved_to_index": improved_to_index,
        "eliminated_temp_sort": eliminated_temp_sort,
        "verdict_badge": verdict_badge,
        "feedback": feedback,
        "explanation": scenario["explanation"],
        "before_plan": before_plan,
        "after_plan": after_plan,
    }
