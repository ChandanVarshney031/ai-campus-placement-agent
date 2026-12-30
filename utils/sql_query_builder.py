"""
SQL Query Builder for Interview-Style Questions.

Provides:
- Schema-based SQL exercises organized by progression track (joins, window_functions, aggregation)
- Safe read-only in-memory SQLite query execution and result verification
- Hints per exercise and interview-pattern tagging
"""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List

SQL_EXERCISES: List[Dict[str, Any]] = [
    {
        "id": "sql-join-1",
        "track": "joins",
        "pattern": "Left Join / Missing Records",
        "title": "Departments Without Employees",
        "schema": "departments(id, name), employees(id, name, dept_id, salary)",
        "prompt": "Find the names of all departments that currently have zero employees.",
        "hint": "Use a LEFT JOIN from departments to employees and filter WHERE employees.id IS NULL.",
        "seed_sql": """
            CREATE TABLE departments (id INTEGER, name TEXT);
            CREATE TABLE employees (id INTEGER, name TEXT, dept_id INTEGER, salary INTEGER);
            INSERT INTO departments VALUES (1, 'Engineering'), (2, 'HR'), (3, 'Legal');
            INSERT INTO employees VALUES (10, 'Alice', 1, 120000), (11, 'Bob', 2, 80000);
        """,
        "solution_sql": "SELECT d.name FROM departments d LEFT JOIN employees e ON d.id = e.dept_id WHERE e.id IS NULL;",
    },
    {
        "id": "sql-win-1",
        "track": "window_functions",
        "pattern": "Top-N per Group (DENSE_RANK)",
        "title": "Highest Paid Employee Per Department",
        "schema": "employees(id, name, dept_id, salary)",
        "prompt": "Return (name, salary) of the highest-paid employee in each department, ordered by salary DESC.",
        "hint": "Use DENSE_RANK() OVER (PARTITION BY dept_id ORDER BY salary DESC) in a CTE and filter rnk = 1.",
        "seed_sql": """
            CREATE TABLE employees (id INTEGER, name TEXT, dept_id INTEGER, salary INTEGER);
            INSERT INTO employees VALUES (1, 'Alice', 1, 120000), (2, 'Charlie', 1, 110000), (3, 'Bob', 2, 95000);
        """,
        "solution_sql": """
            WITH ranked AS (
                SELECT name, salary, DENSE_RANK() OVER (PARTITION BY dept_id ORDER BY salary DESC) AS rnk
                FROM employees
            )
            SELECT name, salary FROM ranked WHERE rnk = 1 ORDER BY salary DESC;
        """,
    },
]


class SQLBuilderError(Exception):
    """Domain error with HTTP status code for SQL query builder."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def verify_sql_query(exercise_id: str, user_sql: str) -> Dict[str, Any]:
    ex = next((e for e in SQL_EXERCISES if e["id"] == exercise_id), None)
    if not ex:
        raise SQLBuilderError("SQL exercise not found.", 404)

    cleaned = user_sql.strip()
    if not cleaned:
        raise SQLBuilderError("SQL query is required.", 400)

    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise SQLBuilderError("Only read-only SELECT or WITH queries are permitted.", 400)
    for forbidden in ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "ATTACH "):
        if forbidden in upper:
            raise SQLBuilderError(f"Forbidden SQL keyword detected: {forbidden.strip()}", 400)

    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(ex["seed_sql"])
        expected_rows = conn.execute(ex["solution_sql"]).fetchall()
        try:
            user_cur = conn.execute(cleaned)
            user_rows = user_cur.fetchall()
            columns = [desc[0] for desc in (user_cur.description or [])]
        except sqlite3.Error as exc:
            raise SQLBuilderError(f"SQL syntax/runtime error: {exc}", 400)
    finally:
        conn.close()

    is_correct = user_rows == expected_rows
    return {
        "exercise_id": exercise_id,
        "is_correct": is_correct,
        "columns": columns,
        "rows": [list(r) for r in user_rows],
        "expected_count": len(expected_rows),
        "actual_count": len(user_rows),
    }
