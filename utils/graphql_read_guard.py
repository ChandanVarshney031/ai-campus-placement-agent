"""GraphQL read-layer query depth/complexity guard and persisted-query allowlist.

Protects dashboard and analytics GraphQL endpoints from expensive nested
queries and restricts production requests to registered persisted queries.
"""

from __future__ import annotations

from typing import Any, Dict, Set


def estimate_query_depth(query: str) -> int:
    """Estimate nesting depth of a GraphQL query string by brace tracking."""
    depth = 0
    max_depth = 0
    for ch in query or "":
        if ch == "{":
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif ch == "}":
            depth = max(0, depth - 1)
    return max_depth


def validate_graphql_read_query(
    query: str,
    max_depth: int = 5,
    allowlist_hashes: Set[str] | None = None,
    query_hash: str = "",
) -> Dict[str, Any]:
    """Validate GraphQL read query against depth limits and optional persisted allowlist."""
    depth = estimate_query_depth(query)
    if depth > max(1, int(max_depth)):
        return {"allowed": False, "reason": "max_depth_exceeded", "depth": depth}
    if allowlist_hashes is not None and query_hash.strip() not in allowlist_hashes:
        return {"allowed": False, "reason": "query_not_in_allowlist", "depth": depth}
    return {"allowed": True, "reason": "ok", "depth": depth}
