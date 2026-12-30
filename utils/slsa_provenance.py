"""SLSA-style build provenance attestation generator for container images."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict


def build_provenance_statement(
    image_name: str,
    image_digest: str,
    git_commit: str,
    builder_id: str = "https://github.com/actions/runner",
    repo: str = "deepikagandla74/ai-campus-placement-agent",
) -> Dict[str, object]:
    if not image_digest.startswith("sha256:"):
        raise ValueError("image_digest must start with 'sha256:'")
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [
            {
                "name": image_name,
                "digest": {"sha256": image_digest.split(":", 1)[1]},
            }
        ],
        "predicateType": "https://slsa.dev/provenance/v1",
        "predicate": {
            "buildDefinition": {
                "buildType": "https://slsa.dev/container-build/v1",
                "externalParameters": {"repository": repo, "commit": git_commit},
            },
            "runDetails": {
                "builder": {"id": builder_id},
                "metadata": {"finishedOn": datetime.now(timezone.utc).isoformat()},
            },
        },
    }
