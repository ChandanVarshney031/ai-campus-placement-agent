"""Preview deployment namespace and seed configuration helpers.

Generates isolated schema/prefix names per pull-request preview environment.
"""

from __future__ import annotations

import re
from typing import Dict


def build_preview_namespace(pr_number: int | str) -> Dict[str, str]:
    """Create an isolated database schema and storage prefix for a PR preview."""
    clean = re.sub(r"[^0-9]", "", str(pr_number)) or "0"
    return {
        "pr_number": clean,
        "db_schema": f"preview_pr_{clean}",
        "storage_prefix": f"previews/pr-{clean}/",
        "demo_tenant_id": f"demo_pr_{clean}",
    }
