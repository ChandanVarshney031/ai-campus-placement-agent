"""
Mind-Map Builder for Topic Relationships.

Provides:
- Mind-map storage (nodes, parent-child edges, attached study notes)
- Save and shareable token links
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection


class MindMapError(Exception):
    """Domain error with HTTP status code for mind-map builder."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS topic_mind_maps (
            map_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            share_token TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            nodes_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def save_mind_map(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    title = str(payload.get("title") or "Topic Mind Map").strip()[:120]
    nodes = payload.get("nodes") or []
    if not isinstance(nodes, list) or not nodes:
        raise MindMapError("At least one node is required.", 400)

    map_id = f"mm-{uuid.uuid4().hex[:10]}"
    share_token = uuid.uuid4().hex[:12]
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO topic_mind_maps (map_id, user_id, share_token, title, nodes_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (map_id, user_id, share_token, title, json.dumps(nodes), now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "map_id": map_id,
        "share_token": share_token,
        "title": title,
        "nodes": nodes,
        "created_at": now_iso,
    }


def list_mind_maps(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM topic_mind_maps WHERE user_id = ? ORDER BY created_at DESC LIMIT 15",
            (user_id,),
        ).fetchall()
        return [
            {
                "map_id": r["map_id"],
                "share_token": r["share_token"],
                "title": r["title"],
                "nodes": json.loads(r["nodes_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def get_shared_mind_map(share_token: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        r = conn.execute(
            "SELECT * FROM topic_mind_maps WHERE share_token = ?",
            (share_token,),
        ).fetchone()
        if not r:
            raise MindMapError("Shared mind map not found.", 404)
        return {
            "map_id": r["map_id"],
            "title": r["title"],
            "nodes": json.loads(r["nodes_json"]),
            "created_at": r["created_at"],
        }
    finally:
        conn.close()
