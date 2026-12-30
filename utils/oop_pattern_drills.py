"""
OOP Design-Pattern Recognition Drills.

Provides:
- Pattern recognition exercise bank with Java, Python, and C# code variants
- Instant feedback with explanations
- "When to use" follow-up guidance
- Accuracy tracking in SQLite
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

OOP_DRILLS: List[Dict[str, Any]] = [
    {
        "drill_id": "strategy-pattern",
        "correct_pattern": "Strategy",
        "options": ["Singleton", "Strategy", "Observer", "Decorator"],
        "explanation": "Encapsulates interchangeable algorithms (e.g., payment or sorting strategies) behind a common interface.",
        "when_to_use": "Use Strategy when you need to swap algorithms at runtime without a giant if/elif chain.",
        "snippets": {
            "python": "class PaymentContext:\n    def __init__(self, strategy):\n        self._strategy = strategy\n    def pay(self, amount):\n        return self._strategy.execute(amount)",
            "java": "public class PaymentContext {\n    private final PaymentStrategy strategy;\n    public PaymentContext(PaymentStrategy s) { this.strategy = s; }\n    public void pay(int amt) { strategy.execute(amt); }\n}",
            "csharp": "public class PaymentContext {\n    private readonly IPaymentStrategy _strategy;\n    public PaymentContext(IPaymentStrategy s) => _strategy = s;\n    public void Pay(int amt) => _strategy.Execute(amt);\n}",
        },
    },
    {
        "drill_id": "observer-pattern",
        "correct_pattern": "Observer",
        "options": ["Factory", "Adapter", "Observer", "Singleton"],
        "explanation": "Maintains a list of subscribers and notifies them automatically when subject state changes.",
        "when_to_use": "Use Observer for event-driven systems, UI listeners, or pub/sub notifications.",
        "snippets": {
            "python": "class EventBus:\n    def __init__(self):\n        self._subs = []\n    def subscribe(self, fn): self._subs.append(fn)\n    def publish(self, ev): [fn(ev) for fn in self._subs]",
            "java": "public class EventBus {\n    private List<Consumer<String>> subs = new ArrayList<>();\n    public void subscribe(Consumer<String> s) { subs.add(s); }\n    public void publish(String ev) { subs.forEach(s -> s.accept(ev)); }\n}",
            "csharp": "public class EventBus {\n    private readonly List<Action<string>> _subs = new();\n    public void Subscribe(Action<string> s) => _subs.Add(s);\n    public void Publish(string ev) => _subs.ForEach(s => s(ev));\n}",
        },
    },
    {
        "drill_id": "factory-pattern",
        "correct_pattern": "Factory Method",
        "options": ["Factory Method", "Singleton", "Proxy", "Strategy"],
        "explanation": "Delegates object instantiation to a creator method rather than calling constructors directly.",
        "when_to_use": "Use Factory Method when the exact concrete class to instantiate is decided at runtime.",
        "snippets": {
            "python": "def create_notifier(channel: str):\n    if channel == 'email': return EmailNotifier()\n    return PushNotifier()",
            "java": "public static Notifier createNotifier(String channel) {\n    return \"email\".equals(channel) ? new EmailNotifier() : new PushNotifier();\n}",
            "csharp": "public static INotifier CreateNotifier(string channel) =>\n    channel == \"email\" ? new EmailNotifier() : new PushNotifier();",
        },
    },
]


class OOPDrillError(Exception):
    """Domain error with HTTP status code for OOP pattern drills."""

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
        CREATE TABLE IF NOT EXISTS oop_drill_attempts (
            attempt_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            drill_id TEXT NOT NULL,
            selected_pattern TEXT NOT NULL,
            is_correct INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def submit_drill_answer(user_id: str, drill_id: str, selected_pattern: str) -> Dict[str, Any]:
    drill = next((d for d in OOP_DRILLS if d["drill_id"] == drill_id), None)
    if not drill:
        raise OOPDrillError("Drill not found.", 404)

    is_correct = selected_pattern.strip().lower() == drill["correct_pattern"].lower()
    attempt_id = f"oop-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO oop_drill_attempts (attempt_id, user_id, drill_id, selected_pattern, is_correct, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (attempt_id, user_id, drill_id, selected_pattern.strip(), 1 if is_correct else 0, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "attempt_id": attempt_id,
        "drill_id": drill_id,
        "is_correct": is_correct,
        "correct_pattern": drill["correct_pattern"],
        "explanation": drill["explanation"],
        "when_to_use": drill["when_to_use"],
    }


def get_drill_stats(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT is_correct FROM oop_drill_attempts WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    total = len(rows)
    correct = sum(1 for r in rows if r["is_correct"])
    accuracy = round((correct / total) * 100.0, 1) if total else 0.0
    return {"total_attempts": total, "correct_attempts": correct, "accuracy_pct": accuracy}
