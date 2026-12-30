"""Microservices communication protocol selector (REST, gRPC, async messaging)."""
from __future__ import annotations

from typing import Dict


def recommend_protocol(low_latency: bool, strong_schema: bool, async_decoupled: bool) -> Dict[str, str]:
    if async_decoupled:
        return {"protocol": "message_queue", "reason": "Decouples producers and consumers for bursty/async work."}
    if low_latency and strong_schema:
        return {"protocol": "grpc", "reason": "HTTP/2 + Protobuf gives low latency and strict contracts."}
    return {"protocol": "rest_json", "reason": "Widely compatible and simple to debug for standard CRUD APIs."}
