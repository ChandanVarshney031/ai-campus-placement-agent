"""Data-migration pipeline helper with SHA-256 checksum validation and rollback."""
from __future__ import annotations

import hashlib
import json
from typing import Dict, List


def compute_rows_checksum(rows: List[Dict[str, object]]) -> str:
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_migration(source_rows: List[Dict[str, object]], target_rows: List[Dict[str, object]]) -> Dict[str, object]:
    src_sum = compute_rows_checksum(source_rows)
    dst_sum = compute_rows_checksum(target_rows)
    ok = src_sum == dst_sum
    return {
        "valid": ok,
        "source_count": len(source_rows),
        "target_count": len(target_rows),
        "source_checksum": src_sum,
        "target_checksum": dst_sum,
        "action": "commit" if ok else "rollback",
    }
