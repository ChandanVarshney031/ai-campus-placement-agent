"""
System-Design Whiteboard with AI Review.

Provides:
- Common-pattern templates (URL Shortener, Chat System, Rate Limiter)
- Session recording & diagram/transcript persistence
- Rubric-based AI review scoring (Scalability, Reliability, Data Modeling, Clarity)
- Score history tracking
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

PATTERN_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "url-shortener",
        "name": "URL Shortener (TinyURL)",
        "nodes": [
            {"type": "Client", "x": 60, "y": 140, "label": "Client"},
            {"type": "LoadBalancer", "x": 210, "y": 140, "label": "API Gateway / LB"},
            {"type": "Service", "x": 380, "y": 140, "label": "Shortener Service"},
            {"type": "Cache", "x": 550, "y": 70, "label": "Redis Cache"},
            {"type": "Database", "x": 550, "y": 210, "label": "NoSQL / SQL DB"},
        ],
    },
    {
        "id": "chat-system",
        "name": "Real-Time Chat System",
        "nodes": [
            {"type": "Client", "x": 60, "y": 140, "label": "Mobile/Web Client"},
            {"type": "LoadBalancer", "x": 210, "y": 140, "label": "WebSocket Gateway"},
            {"type": "Service", "x": 380, "y": 140, "label": "Chat Service"},
            {"type": "Queue", "x": 550, "y": 80, "label": "Kafka / Message Queue"},
            {"type": "Database", "x": 550, "y": 200, "label": "Message Store"},
        ],
    },
    {
        "id": "rate-limiter",
        "name": "Distributed Rate Limiter",
        "nodes": [
            {"type": "Client", "x": 60, "y": 140, "label": "API Client"},
            {"type": "LoadBalancer", "x": 220, "y": 140, "label": "API Gateway"},
            {"type": "Cache", "x": 400, "y": 80, "label": "Redis Token Bucket"},
            {"type": "Service", "x": 400, "y": 200, "label": "Backend Service"},
        ],
    },
]


class WhiteboardError(Exception):
    """Domain error with HTTP status code for system-design whiteboard."""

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
        CREATE TABLE IF NOT EXISTS system_design_reviews (
            review_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            nodes_json TEXT NOT NULL,
            transcript TEXT NOT NULL,
            overall_score INTEGER NOT NULL,
            rubric_json TEXT NOT NULL,
            feedback_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def evaluate_whiteboard_submission(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    title = str(payload.get("title") or "System Design Session").strip()
    nodes = payload.get("nodes") or []
    if not isinstance(nodes, list):
        nodes = []
    transcript = str(payload.get("transcript") or "").strip()

    if not nodes and not transcript:
        raise WhiteboardError("Provide at least one diagram shape or narration transcript.", 400)

    node_types = {str(n.get("type") or "").lower() for n in nodes if isinstance(n, dict)}
    text_lower = transcript.lower()

    # Rubric dimensions (each 0-25, total 0-100)
    scalability = 10
    if "loadbalancer" in node_types or "load balancer" in text_lower or "sharding" in text_lower:
        scalability += 8
    if "cache" in node_types or "redis" in text_lower or "cdn" in text_lower:
        scalability += 7

    reliability = 10
    if "queue" in node_types or "kafka" in text_lower or "replica" in text_lower or "failover" in text_lower:
        reliability += 15
    elif len(nodes) >= 3:
        reliability += 7

    data_modeling = 10
    if "database" in node_types or "sql" in text_lower or "nosql" in text_lower or "schema" in text_lower:
        data_modeling += 15
    elif len(nodes) >= 2:
        data_modeling += 5

    clarity = 10
    if len(transcript.split()) >= 15:
        clarity += 10
    if len(nodes) >= 4:
        clarity += 5

    rubric = {
        "scalability": min(25, scalability),
        "reliability": min(25, reliability),
        "data_modeling": min(25, data_modeling),
        "communication_clarity": min(25, clarity),
    }
    overall_score = sum(rubric.values())

    feedback: List[str] = []
    if rubric["scalability"] < 20:
        feedback.append("Add a Load Balancer or Caching layer (e.g., Redis/CDN) to handle read/write scale.")
    if rubric["reliability"] < 20:
        feedback.append("Consider async queues, replication, or failover strategies for fault tolerance.")
    if rubric["data_modeling"] < 20:
        feedback.append("Explicitly define your database choice (SQL vs NoSQL) and partitioning strategy.")
    if rubric["communication_clarity"] < 20:
        feedback.append("Expand your narration transcript to explain trade-offs, bottlenecks, and QPS estimates.")
    if not feedback:
        feedback.append("Strong architecture! Clear separation of concerns, caching, and fault-tolerant design.")

    review_id = f"sd-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO system_design_reviews (
                review_id, user_id, title, nodes_json, transcript,
                overall_score, rubric_json, feedback_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                user_id,
                title[:150],
                json.dumps(nodes),
                transcript[:4000],
                overall_score,
                json.dumps(rubric),
                json.dumps(feedback),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "review_id": review_id,
        "title": title,
        "overall_score": overall_score,
        "rubric": rubric,
        "feedback": feedback,
        "created_at": now_iso,
    }


def list_review_history(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM system_design_reviews WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "review_id": r["review_id"],
                "title": r["title"],
                "overall_score": r["overall_score"],
                "rubric": json.loads(r["rubric_json"]),
                "feedback": json.loads(r["feedback_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()
