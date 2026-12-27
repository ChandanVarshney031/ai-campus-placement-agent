"""
Durable Asynchronous Task State Store (utils/async_task_store.py)
=================================================================
Persists asynchronous analysis task progress, milestones, and results in SQLite
so status queries succeed across serverless instances and process restarts (#1040).
"""

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional
from db.connection import open_sqlite_connection


class DurableTaskStore:
    """SQLite-backed store for asynchronous analysis task state."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or os.environ.get(
            "ASYNC_TASK_DB_PATH",
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "instance", "async_tasks.db"),
        )
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = open_sqlite_connection(self.db_path, timeout=10.0)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS async_analysis_tasks (
                        task_id TEXT PRIMARY KEY,
                        student_id TEXT,
                        company_name TEXT,
                        resume_filename TEXT,
                        status TEXT NOT NULL,
                        progress INTEGER NOT NULL DEFAULT 0,
                        current_step TEXT,
                        current_step_name TEXT,
                        completed_steps_json TEXT NOT NULL,
                        failed_step TEXT,
                        analysis_id TEXT,
                        redirect_url TEXT,
                        error_message TEXT,
                        completed_sections_json TEXT NOT NULL,
                        milestones_json TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def save_task(self, task_data: Dict[str, Any]) -> None:
        now = time.time()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO async_analysis_tasks (
                        task_id, student_id, company_name, resume_filename,
                        status, progress, current_step, current_step_name,
                        completed_steps_json, failed_step, analysis_id,
                        redirect_url, error_message, completed_sections_json,
                        milestones_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_data["task_id"],
                        task_data.get("student_id"),
                        task_data.get("company_name", ""),
                        task_data.get("resume_filename", ""),
                        task_data.get("status", "queued"),
                        int(task_data.get("progress", 0)),
                        task_data.get("current_step", "step1"),
                        task_data.get("current_step_name", ""),
                        json.dumps(task_data.get("completed_steps", [])),
                        task_data.get("failed_step"),
                        task_data.get("analysis_id"),
                        task_data.get("redirect_url"),
                        task_data.get("error_message"),
                        json.dumps(task_data.get("completed_sections", {})),
                        json.dumps(task_data.get("milestones", [])),
                        float(task_data.get("created_at", now)),
                        now,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM async_analysis_tasks WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
                if not row:
                    return None
                return {
                    "task_id": row["task_id"],
                    "student_id": row["student_id"],
                    "company_name": row["company_name"],
                    "resume_filename": row["resume_filename"],
                    "status": row["status"],
                    "progress": row["progress"],
                    "current_step": row["current_step"],
                    "current_step_name": row["current_step_name"],
                    "completed_steps": json.loads(row["completed_steps_json"]),
                    "failed_step": row["failed_step"],
                    "analysis_id": row["analysis_id"],
                    "redirect_url": row["redirect_url"],
                    "error_message": row["error_message"],
                    "completed_sections": json.loads(row["completed_sections_json"]),
                    "milestones": json.loads(row["milestones_json"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
            finally:
                conn.close()


task_store = DurableTaskStore()
