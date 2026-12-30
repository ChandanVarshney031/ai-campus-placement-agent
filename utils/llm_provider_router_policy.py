"""Multi-provider LLM router with cost/latency/fallback selection and audit records."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class ProviderOption:
    name: str
    cost_per_1k_tokens: float
    avg_latency_ms: float
    healthy: bool = True


@dataclass
class RoutingAuditEntry:
    chosen: str
    fallback_chain: List[str]
    reason: str
    metadata: Dict[str, object] = field(default_factory=dict)


def select_provider(
    options: Iterable[ProviderOption],
    prefer: str = "cost",
) -> RoutingAuditEntry:
    healthy = [o for o in options if o.healthy]
    if not healthy:
        raise RuntimeError("No healthy LLM providers available")
    if prefer == "latency":
        healthy.sort(key=lambda o: (o.avg_latency_ms, o.cost_per_1k_tokens))
        reason = "lowest_latency"
    else:
        healthy.sort(key=lambda o: (o.cost_per_1k_tokens, o.avg_latency_ms))
        reason = "lowest_cost"
    chosen = healthy[0].name
    fallbacks = [o.name for o in healthy[1:]]
    return RoutingAuditEntry(chosen=chosen, fallback_chain=fallbacks, reason=reason)
