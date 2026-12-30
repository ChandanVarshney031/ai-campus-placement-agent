"""Trie-based search-query auto-completion suggestion engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class _TrieNode:
    children: Dict[str, "_TrieNode"] = field(default_factory=dict)
    is_end: bool = False
    weight: int = 0


class QuerySuggestionTrie:
    def __init__(self) -> None:
        self._root = _TrieNode()

    def insert(self, term: str, weight: int = 1) -> None:
        node = self._root
        for ch in term.strip().lower():
            node = node.children.setdefault(ch, _TrieNode())
        node.is_end = True
        node.weight += max(1, weight)

    def suggest(self, prefix: str, limit: int = 8) -> List[str]:
        node = self._root
        clean = prefix.strip().lower()
        for ch in clean:
            if ch not in node.children:
                return []
            node = node.children[ch]

        matches: List[tuple[int, str]] = []

        def _dfs(curr: _TrieNode, path: str) -> None:
            if curr.is_end:
                matches.append((curr.weight, path))
            for ch, nxt in curr.children.items():
                _dfs(nxt, path + ch)

        _dfs(node, clean)
        matches.sort(key=lambda item: (-item[0], item[1]))
        return [term for _, term in matches[: max(0, limit)]]
