import os
import sqlite3
import statistics
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional
from db.connection import open_sqlite_connection


class SqliteProfilerError(Exception):
    """Raised when SQLite WAL profiler benchmark parameters fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def create_wal_tuned_connection(
    db_path: str | Path,
    busy_timeout_ms: int = 5000,
    cache_size_kib: int = -16000,
) -> sqlite3.Connection:
    """
    Opens a SQLite connection configured with production WAL pragmas:
      - PRAGMA journal_mode = WAL
      - PRAGMA synchronous = NORMAL
      - PRAGMA busy_timeout = 5000
      - PRAGMA cache_size = -16000 (16 MiB page cache)
    """
    target = Path(db_path)
    if str(target) != ":memory:":
        os.makedirs(target.parent if str(target.parent) else ".", exist_ok=True)

    conn = open_sqlite_connection(str(target), timeout=max(0.1, busy_timeout_ms / 1000.0))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = " + str(int(busy_timeout_ms)) + ";")
    conn.execute("PRAGMA cache_size = " + str(int(cache_size_kib)) + ";")
    return conn


def create_default_journal_connection(db_path: str | Path) -> sqlite3.Connection:
    """
    Opens a baseline SQLite connection using default rollback `DELETE` journal mode,
    `synchronous = FULL`, and zero busy-retry window (`busy_timeout = 0`) to contrast
    concurrent read/write contention against WAL mode.
    """
    target = Path(db_path)
    if str(target) != ":memory:":
        os.makedirs(target.parent if str(target.parent) else ".", exist_ok=True)

    conn = open_sqlite_connection(str(target), timeout=0.001)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = DELETE;")
    conn.execute("PRAGMA synchronous = FULL;")
    conn.execute("PRAGMA busy_timeout = 0;")
    conn.execute("PRAGMA cache_size = -2000;")
    return conn


def inspect_sqlite_pragmas(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Reads active pragma values from an open SQLite connection."""
    journal_mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
    synchronous_code = int(conn.execute("PRAGMA synchronous;").fetchone()[0])
    busy_timeout = int(conn.execute("PRAGMA busy_timeout;").fetchone()[0])
    cache_size = int(conn.execute("PRAGMA cache_size;").fetchone()[0])

    sync_labels = {0: "OFF", 1: "NORMAL", 2: "FULL", 3: "EXTRA"}

    return {
        "journal_mode": journal_mode,
        "synchronous_code": synchronous_code,
        "synchronous_label": sync_labels.get(synchronous_code, str(synchronous_code)),
        "busy_timeout_ms": busy_timeout,
        "cache_size": cache_size,
        "sqlite_version": sqlite3.sqlite_version,
    }


def _seed_benchmark_table(conn: sqlite3.Connection, seed_rows: int = 250) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS placement_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_code TEXT NOT NULL,
            drive_tag TEXT NOT NULL,
            score REAL NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_placement_events_drive ON placement_events(drive_tag)"
    )
    rows = [
        (f"STU-{i:04d}", f"DRIVE-{(i % 10) + 1}", round(7.0 + (i % 30) * 0.1, 2))
        for i in range(1, seed_rows + 1)
    ]
    conn.executemany(
        "INSERT INTO placement_events (student_code, drive_tag, score) VALUES (?, ?, ?)",
        rows,
    )
    conn.commit()


def _run_single_mode_workload(
    db_path: Path,
    use_wal: bool,
    reader_threads: int,
    writer_threads: int,
    ops_per_worker: int,
) -> Dict[str, Any]:
    setup_conn = (
        create_wal_tuned_connection(db_path)
        if use_wal
        else create_default_journal_connection(db_path)
    )
    try:
        _seed_benchmark_table(setup_conn, seed_rows=200)
        pragma_snapshot = inspect_sqlite_pragmas(setup_conn)
    finally:
        setup_conn.close()

    total_workers = reader_threads + writer_threads
    start_barrier = threading.Barrier(total_workers)
    latencies_ms: List[float] = []
    lat_lock = threading.Lock()
    lock_errors = 0
    successful_reads = 0
    successful_writes = 0

    def reader_worker(worker_idx: int) -> None:
        nonlocal lock_errors, successful_reads
        conn = (
            create_wal_tuned_connection(db_path)
            if use_wal
            else create_default_journal_connection(db_path)
        )
        local_lats: List[float] = []
        local_reads = 0
        local_locks = 0
        try:
            start_barrier.wait(timeout=5.0)
            for op in range(ops_per_worker):
                drive = f"DRIVE-{((worker_idx + op) % 10) + 1}"
                t0 = time.perf_counter()
                try:
                    _ = conn.execute(
                        "SELECT COUNT(*), AVG(score) FROM placement_events WHERE drive_tag = ?",
                        (drive,),
                    ).fetchone()
                    local_reads += 1
                    local_lats.append((time.perf_counter() - t0) * 1000.0)
                except sqlite3.OperationalError:
                    local_locks += 1
        finally:
            conn.close()
            with lat_lock:
                latencies_ms.extend(local_lats)
                successful_reads += local_reads
                lock_errors += local_locks

    def writer_worker(worker_idx: int) -> None:
        nonlocal lock_errors, successful_writes
        conn = (
            create_wal_tuned_connection(db_path)
            if use_wal
            else create_default_journal_connection(db_path)
        )
        local_lats: List[float] = []
        local_writes = 0
        local_locks = 0
        try:
            start_barrier.wait(timeout=5.0)
            for op in range(ops_per_worker):
                t0 = time.perf_counter()
                try:
                    # Use BEGIN IMMEDIATE so write intent acquires the write lock cleanly
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.execute(
                        "INSERT INTO placement_events (student_code, drive_tag, score) VALUES (?, ?, ?)",
                        (f"W{worker_idx}-{op}", f"DRIVE-{(op % 10) + 1}", 8.75),
                    )
                    conn.commit()
                    local_writes += 1
                    local_lats.append((time.perf_counter() - t0) * 1000.0)
                except sqlite3.OperationalError:
                    try:
                        conn.rollback()
                    except sqlite3.Error:
                        pass
                    local_locks += 1
        finally:
            conn.close()
            with lat_lock:
                latencies_ms.extend(local_lats)
                successful_writes += local_writes
                lock_errors += local_locks

    t_wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=total_workers) as pool:
        futures = [pool.submit(reader_worker, r) for r in range(reader_threads)]
        futures.extend(pool.submit(writer_worker, w) for w in range(writer_threads))
        for fut in futures:
            fut.result()
    wall_ms = max(0.01, (time.perf_counter() - t_wall_start) * 1000.0)

    total_attempted = total_workers * ops_per_worker
    total_succeeded = successful_reads + successful_writes
    throughput_ops_sec = round((total_succeeded / (wall_ms / 1000.0)), 1)

    if latencies_ms:
        latencies_ms.sort()
        p50_ms = round(statistics.median(latencies_ms), 3)
        p95_idx = max(0, int(0.95 * len(latencies_ms)) - 1)
        p95_ms = round(latencies_ms[p95_idx], 3)
    else:
        p50_ms = 0.0
        p95_ms = 0.0

    return {
        "mode_label": "WAL + synchronous=NORMAL + busy_timeout=5000" if use_wal else "Default DELETE Journal + busy_timeout=0",
        "pragmas": pragma_snapshot,
        "wall_time_ms": round(wall_ms, 2),
        "total_attempted_ops": total_attempted,
        "successful_reads": successful_reads,
        "successful_writes": successful_writes,
        "total_succeeded_ops": total_succeeded,
        "lock_errors": lock_errors,
        "throughput_ops_per_sec": throughput_ops_sec,
        "p50_op_ms": p50_ms,
        "p95_op_ms": p95_ms,
    }


def run_sqlite_wal_concurrency_benchmark(
    reader_threads: int = 6,
    writer_threads: int = 3,
    ops_per_worker: int = 25,
) -> Dict[str, Any]:
    """
    Runs an isolated temporary-directory multi-threaded read/write throughput
    comparison between default SQLite rollback journal mode and WAL-tuned mode.
    """
    try:
        r_threads = int(reader_threads)
        w_threads = int(writer_threads)
        ops = int(ops_per_worker)
    except (TypeError, ValueError) as exc:
        raise SqliteProfilerError("Thread counts and operations per worker must be integers.") from exc

    if not (1 <= r_threads <= 16):
        raise SqliteProfilerError("reader_threads must be between 1 and 16.")
    if not (1 <= w_threads <= 8):
        raise SqliteProfilerError("writer_threads must be between 1 and 8.")
    if not (5 <= ops <= 100):
        raise SqliteProfilerError("ops_per_worker must be between 5 and 100.")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        default_db = tmp_root / "baseline_default.db"
        wal_db = tmp_root / "tuned_wal.db"

        default_metrics = _run_single_mode_workload(
            db_path=default_db,
            use_wal=False,
            reader_threads=r_threads,
            writer_threads=w_threads,
            ops_per_worker=ops,
        )
        wal_metrics = _run_single_mode_workload(
            db_path=wal_db,
            use_wal=True,
            reader_threads=r_threads,
            writer_threads=w_threads,
            ops_per_worker=ops,
        )

    throughput_ratio = round(
        wal_metrics["throughput_ops_per_sec"]
        / max(default_metrics["throughput_ops_per_sec"], 0.1),
        2,
    )
    lock_errors_eliminated = max(
        0, default_metrics["lock_errors"] - wal_metrics["lock_errors"]
    )

    return {
        "workload": {
            "reader_threads": r_threads,
            "writer_threads": w_threads,
            "ops_per_worker": ops,
            "total_operations": (r_threads + w_threads) * ops,
        },
        "default_mode": default_metrics,
        "wal_mode": wal_metrics,
        "comparison": {
            "throughput_speedup_ratio": throughput_ratio,
            "lock_errors_eliminated": lock_errors_eliminated,
            "wal_zero_lock_errors": wal_metrics["lock_errors"] == 0,
        },
    }
