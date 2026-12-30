"""Lightweight connection-pooling strategy with health checks and eviction."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class PooledConnection:
    conn_id: str
    healthy: bool = True
    in_use: bool = False


@dataclass
class ConnectionPool:
    max_size: int = 10
    connections: List[PooledConnection] = field(default_factory=list)

    def acquire(self, conn_id: str) -> PooledConnection:
        for conn in self.connections:
            if not conn.in_use and conn.healthy:
                conn.in_use = True
                return conn
        if len(self.connections) >= self.max_size:
            raise RuntimeError("Connection pool exhausted")
        conn = PooledConnection(conn_id=conn_id, healthy=True, in_use=True)
        self.connections.append(conn)
        return conn

    def release(self, conn_id: str, healthy: bool = True) -> None:
        for conn in self.connections:
            if conn.conn_id == conn_id:
                conn.in_use = False
                conn.healthy = healthy
                return

    def evict_unhealthy(self) -> int:
        before = len(self.connections)
        self.connections = [c for c in self.connections if c.healthy or c.in_use]
        return before - len(self.connections)
