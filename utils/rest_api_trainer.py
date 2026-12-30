"""
REST API Design Principles Trainer.

Provides:
- API design exercise scenarios
- Rubric-based self/peer review
- Common anti-pattern catalog
- Sample-design comparison library
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

API_SCENARIOS: List[Dict[str, Any]] = [
    {
        "id": "orders-api",
        "title": "E-Commerce Orders & Checkout API",
        "prompt": "Design REST endpoints for creating orders, listing user orders with pagination, and cancelling an order.",
        "reference_design": [
            "POST /api/v1/orders (201 Created)",
            "GET /api/v1/orders?page=1&limit=20 (200 OK)",
            "PATCH /api/v1/orders/{orderId} (200 OK)",
        ],
    },
    {
        "id": "drives-api",
        "title": "Campus Placement Drives API",
        "prompt": "Design endpoints for listing eligible drives, registering a student, and fetching shortlist results.",
        "reference_design": [
            "GET /api/v1/drives?branch=CSE&minCgpa=7.5 (200 OK)",
            "POST /api/v1/drives/{driveId}/registrations (201 Created)",
            "GET /api/v1/drives/{driveId}/shortlist (200 OK)",
        ],
    },
]

ANTI_PATTERNS: List[Dict[str, str]] = [
    {
        "name": "Verbs in Resource URLs",
        "bad": "POST /api/createOrder or GET /api/getUsers",
        "good": "POST /api/v1/orders and GET /api/v1/users",
    },
    {
        "name": "200 OK for Errors",
        "bad": "Returning HTTP 200 with {\"error\": \"Not found\"}",
        "good": "Return HTTP 404 Not Found with a structured error payload",
    },
    {
        "name": "Unpaginated List Endpoints",
        "bad": "GET /api/v1/orders returning 100,000 rows at once",
        "good": "GET /api/v1/orders?page=1&limit=20 with pagination metadata",
    },
]


class RestApiTrainerError(Exception):
    """Domain error with HTTP status code for REST API trainer."""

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
        CREATE TABLE IF NOT EXISTS rest_api_reviews (
            review_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            scenario_id TEXT NOT NULL,
            proposed_endpoints TEXT NOT NULL,
            overall_score INTEGER NOT NULL,
            rubric_json TEXT NOT NULL,
            feedback_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def evaluate_api_design(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    scenario_id = str(payload.get("scenario_id") or "orders-api").strip()
    proposed = str(payload.get("proposed_endpoints") or "").strip()
    if not proposed:
        raise RestApiTrainerError("proposed_endpoints is required.", 400)

    lower = proposed.lower()
    naming = 25 if not any(v in lower for v in ("/create", "/get", "/delete", "/update")) else 12
    methods = 25 if any(m in lower for m in ("get ", "post ", "patch ", "put ", "delete ")) else 12
    pagination = 25 if any(p in lower for p in ("page=", "limit=", "cursor=", "201", "404")) else 14
    versioning = 25 if "/v1" in lower or "/v2" in lower else 15

    rubric = {
        "resource_naming": naming,
        "http_methods_status": methods,
        "pagination_filtering": pagination,
        "versioning_hygiene": versioning,
    }
    overall_score = sum(rubric.values())

    feedback: List[str] = []
    if naming < 20:
        feedback.append("Avoid verbs in URLs; use plural nouns and HTTP methods instead.")
    if pagination < 20:
        feedback.append("Include pagination query params (page/limit) and explicit status codes (201, 404).")
    if versioning < 20:
        feedback.append("Prefix endpoints with /v1/ for backward-compatible API evolution.")
    if not feedback:
        feedback.append("Clean RESTful design with noun-based resources, proper methods, and versioning.")

    review_id = f"api-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO rest_api_reviews (
                review_id, user_id, scenario_id, proposed_endpoints,
                overall_score, rubric_json, feedback_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                user_id,
                scenario_id,
                proposed[:3000],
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
        "scenario_id": scenario_id,
        "overall_score": overall_score,
        "rubric": rubric,
        "feedback": feedback,
        "created_at": now_iso,
    }


def list_api_reviews(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM rest_api_reviews WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "review_id": r["review_id"],
                "scenario_id": r["scenario_id"],
                "overall_score": r["overall_score"],
                "rubric": json.loads(r["rubric_json"]),
                "feedback": json.loads(r["feedback_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()
