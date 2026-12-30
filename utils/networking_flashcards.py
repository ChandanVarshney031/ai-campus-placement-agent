"""
Networking Basics Flashcards with Spaced Repetition.

Provides:
- Difficulty-tagged flashcard deck (easy, medium, hard)
- Scenario question per concept
- Spaced-repetition (SRS) scheduling in SQLite
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

NETWORKING_DECK: List[Dict[str, Any]] = [
    {
        "card_id": "net-1",
        "concept": "TCP vs UDP",
        "difficulty": "easy",
        "front": "When would you choose UDP over TCP?",
        "back": "Use UDP for low-latency real-time streams (video calls, gaming, DNS) where occasional packet loss is acceptable.",
        "scenario": "You are designing a live multiplayer game server—why is UDP preferred over TCP?",
    },
    {
        "card_id": "net-2",
        "concept": "HTTP/HTTPS & TLS Handshake",
        "difficulty": "medium",
        "front": "What happens during a TLS handshake?",
        "back": "Client and server negotiate cipher suites, verify the server's X.509 certificate, and establish a shared symmetric session key.",
        "scenario": "A browser warns 'Certificate Expired' on your campus portal—which step of the TLS handshake failed?",
    },
    {
        "card_id": "net-3",
        "concept": "DNS Resolution",
        "difficulty": "medium",
        "front": "Trace the hierarchy of a recursive DNS lookup.",
        "back": "Browser/OS Cache -> Recursive Resolver -> Root Nameserver -> TLD Nameserver (.com) -> Authoritative Nameserver.",
        "scenario": "After updating an A-record, some users still hit the old IP—what DNS parameter controls this?",
    },
    {
        "card_id": "net-4",
        "concept": "Subnetting & CIDR",
        "difficulty": "hard",
        "front": "How many usable host IPs are in a /24 IPv4 subnet?",
        "back": "254 usable host IPs (2^8 - 2, excluding network and broadcast addresses).",
        "scenario": "You need to allocate a subnet for 500 pods in a cluster—what minimum CIDR prefix length do you need?",
    },
]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS networking_srs (
            user_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            interval_days INTEGER NOT NULL DEFAULT 1,
            next_review_date TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, card_id)
        );
        """
    )
    conn.commit()
    return conn


def get_deck_with_srs(user_id: str, difficulty: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT card_id, interval_days, next_review_date FROM networking_srs WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    srs_map = {r["card_id"]: dict(r) for r in rows}
    cards = NETWORKING_DECK
    if difficulty:
        target = difficulty.strip().lower()
        cards = [c for c in cards if c["difficulty"] == target]

    return [
        {
            **c,
            "next_review_date": srs_map[c["card_id"]]["next_review_date"] if c["card_id"] in srs_map else None,
        }
        for c in cards
    ]


def record_card_review(user_id: str, card_id: str, quality: str = "good") -> Dict[str, Any]:
    now = _utc_now()
    interval = 1 if quality == "again" else (3 if quality == "good" else 7)
    next_date = (now + timedelta(days=interval)).date().isoformat()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO networking_srs (user_id, card_id, interval_days, next_review_date, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, card_id) DO UPDATE SET
                interval_days = excluded.interval_days,
                next_review_date = excluded.next_review_date,
                updated_at = excluded.updated_at
            """,
            (user_id, card_id, interval, next_date, now.isoformat()),
        )
        conn.commit()
    finally:
        conn.close()

    return {"card_id": card_id, "interval_days": interval, "next_review_date": next_date}
