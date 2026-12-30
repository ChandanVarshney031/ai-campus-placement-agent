"""Duplicate-upload detection helper using SHA-256 content hashing."""
from __future__ import annotations

import hashlib
from typing import Dict, Set


def compute_content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_duplicate_upload(data: bytes, existing_hashes: Set[str]) -> Dict[str, object]:
    digest = compute_content_hash(data)
    return {
        "sha256": digest,
        "is_duplicate": digest in existing_hashes,
    }
