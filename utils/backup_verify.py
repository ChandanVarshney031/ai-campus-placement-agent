"""Backup verification and restore metadata helpers for disaster recovery.

Computes SHA-256 checksums for database backup files and validates integrity
before running a restore drill.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict


def compute_backup_checksum(file_path: str | Path) -> str:
    """Compute the SHA-256 hex digest of a backup file."""
    path = Path(file_path)
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_backup_integrity(file_path: str | Path, expected_sha256: str) -> Dict[str, object]:
    """Verify a backup file's SHA-256 checksum against an expected digest."""
    actual = compute_backup_checksum(file_path)
    return {
        "file": str(file_path),
        "expected": expected_sha256.strip().lower(),
        "actual": actual,
        "valid": actual == expected_sha256.strip().lower(),
    }
