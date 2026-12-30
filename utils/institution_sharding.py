"""Consistent-hash database sharding strategy keyed by institution ID."""
from __future__ import annotations

import hashlib
from typing import Dict, List


class InstitutionShardRouter:
    def __init__(self, shards: List[str]) -> None:
        if not shards:
            raise ValueError("shards cannot be empty")
        self.shards = list(shards)

    def shard_for(self, institution_id: str) -> str:
        digest = hashlib.sha256(institution_id.strip().lower().encode("utf-8")).hexdigest()
        idx = int(digest[:8], 16) % len(self.shards)
        return self.shards[idx]

    def distribution(self, institution_ids: List[str]) -> Dict[str, List[str]]:
        mapping: Dict[str, List[str]] = {s: [] for s in self.shards}
        for inst_id in institution_ids:
            mapping[self.shard_for(inst_id)].append(inst_id)
        return mapping
