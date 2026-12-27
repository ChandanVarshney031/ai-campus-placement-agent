"""Server-side form draft merge helper using last-write-wins timestamps.

Reconciles localStorage and server-side drafts across devices cleanly.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict


def merge_form_drafts(
    local_draft: Dict[str, object],
    server_draft: Dict[str, object],
) -> Dict[str, object]:
    """Select the newer draft between localStorage and server using updated_at ISO timestamps."""
    try:
        local_ts = datetime.fromisoformat(str(local_draft.get("updated_at", "")).replace("Z", "+00:00"))
    except ValueError:
        return {"source": "server", "draft": dict(server_draft)}
    try:
        server_ts = datetime.fromisoformat(str(server_draft.get("updated_at", "")).replace("Z", "+00:00"))
    except ValueError:
        return {"source": "local", "draft": dict(local_draft)}

    if local_ts >= server_ts:
        return {"source": "local", "draft": dict(local_draft)}
    return {"source": "server", "draft": dict(server_draft)}
