"""Outbound webhook signing, retry backoff, and dead-letter queue helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import json
from typing import Dict, List


@dataclass
class WebhookDelivery:
    delivery_id: str
    url: str
    event: str
    payload: Dict[str, object]
    attempts: int = 0
    max_attempts: int = 3
    status: str = "pending"
    last_error: str = ""


def sign_payload(secret: str, payload: Dict[str, object]) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_signature(secret: str, payload: Dict[str, object], signature: str) -> bool:
    expected = sign_payload(secret, payload)
    return hmac.compare_digest(expected, signature)


def backoff_seconds(attempt: int, base: int = 5, cap: int = 300) -> int:
    return min(cap, base * (2 ** max(0, attempt - 1)))


class DeadLetterQueue:
    def __init__(self) -> None:
        self.items: List[WebhookDelivery] = []

    def record_failure(self, delivery: WebhookDelivery, error: str) -> str:
        delivery.attempts += 1
        delivery.last_error = error
        if delivery.attempts >= delivery.max_attempts:
            delivery.status = "dead_letter"
            self.items.append(delivery)
        else:
            delivery.status = "retrying"
        return delivery.status
