"""Containerized lab environment spec builder for Linux, Git, and Docker practice."""
from __future__ import annotations

from typing import Dict


LAB_IMAGES: Dict[str, str] = {
    "linux": "ubuntu:24.04",
    "git": "alpine/git:latest",
    "docker": "docker:dind",
}


def build_lab_spec(track: str, cpu_limit: float = 0.5, memory_mb: int = 512) -> Dict[str, object]:
    key = track.strip().lower()
    return {
        "track": key,
        "image": LAB_IMAGES.get(key, LAB_IMAGES["linux"]),
        "cpu_limit": max(0.1, cpu_limit),
        "memory_mb": max(128, memory_mb),
        "network_isolated": True,
        "read_only_root": False,
    }
