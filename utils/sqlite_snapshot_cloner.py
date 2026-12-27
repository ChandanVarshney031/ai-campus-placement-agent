import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from db.connection import open_sqlite_connection


class SqliteSnapshotClonerError(Exception):
    """Base exception for SQLite snapshot cloner operations."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class SqliteVmBudgetExceededError(SqliteSnapshotClonerError):
    """Raised when a sandboxed query exceeds its SQLite VM instruction step budget."""


class SqliteVmStepMeter:
    """
    Attaches a `set_progress_handler` callback to a SQLite connection to meter
    exact Virtual Machine (VM) instruction steps executed by statements and
    abort execution immediately if `max_vm_steps` is exceeded.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        step_quantum: int = 100,
        max_vm_steps: Optional[int] = None,
    ) -> None:
        if int(step_quantum) < 1:
            raise SqliteSnapshotClonerError("step_quantum must be at least 1.")
        if max_vm_steps is not None and int(max_vm_steps) < 1:
            raise SqliteSnapshotClonerError("max_vm_steps must be positive when specified.")

        self._conn = conn
        self._step_quantum = int(step_quantum)
        self._max_vm_steps = int(max_vm_steps) if max_vm_steps is not None else None
        self._callbacks_invoked = 0
        self._budget_tripped = False

    @property
    def step_quantum(self) -> int:
        return self._step_quantum

    @property
    def callbacks_invoked(self) -> int:
        return self._callbacks_invoked

    @property
    def estimated_vm_steps(self) -> int:
        return self._callbacks_invoked * self._step_quantum

    @property
    def budget_tripped(self) -> bool:
        return self._budget_tripped

    def _progress_callback(self) -> int:
        self._callbacks_invoked += 1
        if (
            self._max_vm_steps is not None
            and (self._callbacks_invoked * self._step_quantum) > self._max_vm_steps
        ):
            self._budget_tripped = True
            return 1  # Non-zero return instructs SQLite VM to abort with OperationalError
        return 0

    def reset_counter(self) -> None:
        self._callbacks_invoked = 0
        self._budget_tripped = False

    def __enter__(self) -> "SqliteVmStepMeter":
        self._conn.set_progress_handler(self._progress_callback, self._step_quantum)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        try:
            self._conn.set_progress_handler(None, 0)
        except sqlite3.Error:
            pass


def build_default_placement_seed(conn: sqlite3.Connection, row_count: int = 2500) -> None:
    """
    Default schema + synthetic dataset builder used when registering a named
    placement benchmark template without a custom builder callback.
    """
    conn.executescript(
        """
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            roll_no TEXT NOT NULL UNIQUE,
            branch TEXT NOT NULL,
            cgpa REAL NOT NULL,
            active_backlogs INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL
        );

        CREATE TABLE drives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            min_cgpa REAL NOT NULL,
            ctc_lpa REAL NOT NULL
        );
        """
    )

    branches = ("CSE", "IT", "AI&DS", "ECE")
    statuses = ("ELIGIBLE", "SHORTLISTED", "PLACED", "PENDING")
    student_rows = [
        (
            f"BE26{i:05d}",
            branches[i % len(branches)],
            round(6.2 + ((i * 13) % 38) * 0.1, 2),
            1 if (i % 19 == 0) else 0,
            statuses[i % len(statuses)],
        )
        for i in range(1, max(10, int(row_count)) + 1)
    ]
    conn.executemany(
        "INSERT INTO students (roll_no, branch, cgpa, active_backlogs, status) VALUES (?, ?, ?, ?, ?)",
        student_rows,
    )

    drive_rows = [
        ("Atlassian", "SDE-1", 8.0, 48.0),
        ("Barclays", "Graduate Analyst", 7.5, 14.5),
        ("PubMatic", "Associate Software Engineer", 7.0, 12.0),
        ("PhonePe", "Software Engineer", 8.0, 32.0),
        ("NVIDIA", "Systems Software Engineer", 8.5, 36.0),
    ]
    conn.executemany(
        "INSERT INTO drives (company_name, role_title, min_cgpa, ctc_lpa) VALUES (?, ?, ?)",
        drive_rows,
    )
    conn.commit()
    conn.execute("ANALYZE;")
    conn.commit()


class SqliteSnapshotCloner:
    """
    Thread-safe (`threading.RLock`) manager for pre-seeded in-memory SQLite
    templates.

    Maintains read-only `:memory:` template connections (`PRAGMA query_only = ON`)
    and clones isolated writable `:memory:` sandboxes via `sqlite3.Connection.backup()`
    in sub-millisecond time while metering SQLite VM instruction steps via
    `set_progress_handler`.
    """

    def __init__(self, default_step_quantum: int = 100) -> None:
        if int(default_step_quantum) < 1:
            raise SqliteSnapshotClonerError("default_step_quantum must be at least 1.")
        self._default_step_quantum = int(default_step_quantum)
        self._lock = threading.RLock()

        # Maps `template_name` -> metadata & read-only `:memory:` source connection
        self._templates: Dict[str, Dict[str, Any]] = {}
        self._total_clones_issued = 0

    def register_template(
        self,
        template_name: str,
        seed_builder: Optional[Callable[[sqlite3.Connection], None]] = None,
        row_count: int = 2500,
        overwrite: bool = True,
    ) -> Dict[str, Any]:
        """
        Creates and seeds a `:memory:` SQLite database once, sets `PRAGMA query_only = ON`
        so the template cannot be mutated, and caches it for fast `.backup()` cloning.
        """
        clean_name = (template_name or "").strip()
        if not clean_name:
            raise SqliteSnapshotClonerError("template_name is required.")

        with self._lock:
            if clean_name in self._templates and not overwrite:
                meta = self._templates[clean_name]
                return {
                    "template_name": clean_name,
                    "seed_ms": meta["seed_ms"],
                    "page_count": meta["page_count"],
                    "page_size_bytes": meta["page_size_bytes"],
                    "cached": True,
                }

        t0 = time.perf_counter()
        template_conn = open_sqlite_connection(":memory:", check_same_thread=False, track_request=False)
        template_conn.execute("PRAGMA foreign_keys = ON")
        template_conn.row_factory = sqlite3.Row
        try:
            if seed_builder is not None:
                seed_builder(template_conn)
            else:
                build_default_placement_seed(template_conn, row_count=row_count)

            template_conn.commit()
            # Lock template connection into strict read-only mode
            template_conn.execute("PRAGMA query_only = ON;")

            page_count = int(template_conn.execute("PRAGMA page_count;").fetchone()[0])
            page_size = int(template_conn.execute("PRAGMA page_size;").fetchone()[0])
        except Exception as exc:
            template_conn.close()
            raise SqliteSnapshotClonerError(
                f"Failed to build SQLite template '{clean_name}': {exc}"
            ) from exc

        seed_ms = round((time.perf_counter() - t0) * 1000.0, 4)

        with self._lock:
            old_entry = self._templates.get(clean_name)
            if old_entry is not None:
                try:
                    old_entry["conn"].close()
                except sqlite3.Error:
                    pass

            self._templates[clean_name] = {
                "template_name": clean_name,
                "conn": template_conn,
                "seed_ms": seed_ms,
                "page_count": page_count,
                "page_size_bytes": page_size,
                "clone_count": 0,
            }

        return {
            "template_name": clean_name,
            "seed_ms": seed_ms,
            "page_count": page_count,
            "page_size_bytes": page_size,
            "estimated_bytes": page_count * page_size,
            "cached": False,
        }

    def clone_sandbox_connection(
        self,
        template_name: str,
    ) -> Tuple[sqlite3.Connection, float]:
        """
        Clones a pre-seeded read-only `:memory:` template into a fresh, writable
        `:memory:` SQLite connection via `sqlite3.Connection.backup()`, returning
        `(cloned_conn, clone_elapsed_ms)`.
        """
        clean_name = (template_name or "").strip()
        with self._lock:
            entry = self._templates.get(clean_name)
            if entry is None:
                raise SqliteSnapshotClonerError(
                    f"Unknown SQLite snapshot template '{clean_name}'.",
                    status_code=404,
                )

            source_conn: sqlite3.Connection = entry["conn"]
            target_conn = open_sqlite_connection(":memory:")
            target_conn.execute("PRAGMA foreign_keys = ON")
            target_conn.row_factory = sqlite3.Row

            t0 = time.perf_counter()
            try:
                source_conn.backup(target_conn)
            except sqlite3.Error as exc:
                target_conn.close()
                raise SqliteSnapshotClonerError(
                    f"SQLite backup() clone failed for '{clean_name}': {exc}",
                    status_code=500,
                ) from exc

            clone_ms = round((time.perf_counter() - t0) * 1000.0, 4)
            entry["clone_count"] += 1
            self._total_clones_issued += 1

        return target_conn, clone_ms

    def execute_metered_sandbox_query(
        self,
        template_name: str,
        sql: str,
        params: Sequence[Any] = (),
        setup_ddl: Optional[str] = None,
        max_vm_steps: int = 250_000,
        step_quantum: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Clones `template_name` via `.backup()`, optionally applies `setup_ddl`
        (e.g., `CREATE INDEX ...`) on the isolated clone without touching the
        read-only template, and executes `sql` under `set_progress_handler` VM
        step metering.
        """
        clean_sql = (sql or "").strip()
        if not clean_sql:
            raise SqliteSnapshotClonerError("SQL query cannot be empty.")

        quantum = int(step_quantum) if step_quantum is not None else self._default_step_quantum
        sandbox_conn, clone_ms = self.clone_sandbox_connection(template_name)

        try:
            ddl_vm_steps = 0
            ddl_ms = 0.0
            if setup_ddl and setup_ddl.strip():
                with SqliteVmStepMeter(
                    sandbox_conn, step_quantum=quantum, max_vm_steps=max_vm_steps
                ) as ddl_meter:
                    t_ddl = time.perf_counter()
                    try:
                        sandbox_conn.executescript(setup_ddl)
                    except sqlite3.OperationalError as exc:
                        if ddl_meter.budget_tripped:
                            raise SqliteVmBudgetExceededError(
                                f"Setup DDL exceeded SQLite VM step budget ({max_vm_steps} steps)."
                            ) from exc
                        raise SqliteSnapshotClonerError(f"Setup DDL failed: {exc}") from exc
                    ddl_ms = round((time.perf_counter() - t_ddl) * 1000.0, 4)
                    ddl_vm_steps = ddl_meter.estimated_vm_steps

            with SqliteVmStepMeter(
                sandbox_conn, step_quantum=quantum, max_vm_steps=max_vm_steps
            ) as query_meter:
                t_q = time.perf_counter()
                try:
                    cursor = sandbox_conn.execute(clean_sql, tuple(params))
                    rows = [dict(r) for r in cursor.fetchall()]
                except sqlite3.OperationalError as exc:
                    if query_meter.budget_tripped:
                        raise SqliteVmBudgetExceededError(
                            f"Query exceeded SQLite VM step budget ({max_vm_steps} steps)."
                        ) from exc
                    raise SqliteSnapshotClonerError(f"Query execution failed: {exc}") from exc

                query_ms = round((time.perf_counter() - t_q) * 1000.0, 4)
                query_vm_steps = query_meter.estimated_vm_steps

            return {
                "template_name": template_name,
                "clone_ms": clone_ms,
                "ddl_ms": ddl_ms,
                "ddl_vm_steps": ddl_vm_steps,
                "query_ms": query_ms,
                "query_vm_steps": query_vm_steps,
                "total_vm_steps": ddl_vm_steps + query_vm_steps,
                "step_quantum": quantum,
                "max_vm_steps": int(max_vm_steps),
                "row_count": len(rows),
                "rows": rows[:50],
            }
        finally:
            sandbox_conn.close()

    def benchmark_cold_seed_vs_backup_clone(
        self,
        template_name: str = "placement_bench_2500",
        row_count: int = 2500,
        iterations: int = 25,
    ) -> Dict[str, Any]:
        """
        Compares cold schema creation + row seeding latency against warm
        `sqlite3.Connection.backup()` cloning across `iterations` runs.
        """
        try:
            iters = int(iterations)
        except (TypeError, ValueError) as exc:
            raise SqliteSnapshotClonerError("iterations must be an integer between 1 and 200.") from exc

        if not (1 <= iters <= 200):
            raise SqliteSnapshotClonerError("iterations must be between 1 and 200.")

        reg_info = self.register_template(
            template_name=template_name,
            row_count=row_count,
            overwrite=True,
        )
        cold_seed_ms = float(reg_info["seed_ms"])

        clone_samples_ms: List[float] = []
        for _ in range(iters):
            conn, c_ms = self.clone_sandbox_connection(template_name)
            conn.close()
            clone_samples_ms.append(c_ms)

        avg_clone_ms = round(sum(clone_samples_ms) / len(clone_samples_ms), 4)
        min_clone_ms = round(min(clone_samples_ms), 4)
        max_clone_ms = round(max(clone_samples_ms), 4)
        speedup = round(cold_seed_ms / max(avg_clone_ms, 1e-6), 2)

        return {
            "template_name": template_name,
            "row_count": int(row_count),
            "iterations": iters,
            "cold_seed_ms": cold_seed_ms,
            "avg_clone_ms": avg_clone_ms,
            "min_clone_ms": min_clone_ms,
            "max_clone_ms": max_clone_ms,
            "sub_millisecond_clone": avg_clone_ms < 1.0,
            "speedup_factor": speedup,
        }

    def close_all(self) -> None:
        with self._lock:
            for meta in self._templates.values():
                try:
                    meta["conn"].close()
                except sqlite3.Error:
                    pass
            self._templates.clear()

    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            templates_summary = [
                {
                    "template_name": name,
                    "seed_ms": meta["seed_ms"],
                    "page_count": meta["page_count"],
                    "page_size_bytes": meta["page_size_bytes"],
                    "clone_count": meta["clone_count"],
                }
                for name, meta in sorted(self._templates.items())
            ]
            return {
                "templates_cached": len(self._templates),
                "total_clones_issued": self._total_clones_issued,
                "default_step_quantum": self._default_step_quantum,
                "templates": templates_summary,
            }


_DEFAULT_SNAPSHOT_CLONER = SqliteSnapshotCloner()


def get_default_snapshot_cloner() -> SqliteSnapshotCloner:
    return _DEFAULT_SNAPSHOT_CLONER
