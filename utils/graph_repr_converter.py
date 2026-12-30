"""Graph-representation converter drills (edge list, adjacency list, matrix)."""
from __future__ import annotations

from typing import Dict, List, Tuple


def edges_to_adj_list(
    num_nodes: int,
    edges: List[Tuple[int, int]],
    directed: bool = False,
) -> Dict[int, List[int]]:
    adj: Dict[int, List[int]] = {i: [] for i in range(num_nodes)}
    for u, v in edges:
        adj.setdefault(u, []).append(v)
        if not directed:
            adj.setdefault(v, []).append(u)
    return {k: sorted(v) for k, v in adj.items()}


def edges_to_matrix(
    num_nodes: int,
    edges: List[Tuple[int, int]],
    directed: bool = False,
) -> List[List[int]]:
    matrix = [[0] * num_nodes for _ in range(num_nodes)]
    for u, v in edges:
        if 0 <= u < num_nodes and 0 <= v < num_nodes:
            matrix[u][v] = 1
            if not directed:
                matrix[v][u] = 1
    return matrix
