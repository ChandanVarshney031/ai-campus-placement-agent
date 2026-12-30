"""Smart relative-time and absolute tooltip date formatting helpers.

Renders relative strings ('3h ago', 'in 2d') for timestamps within 7 days and
falls back to absolute dates beyond 7 days, paired with ISO <time> values.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, Optional


def format_smart_date(
    iso_timestamp: str,
    now: Optional[datetime] = None,
    relative_window_days: int = 7,
) -> Dict[str, str]:
    """Return display label, tooltip title, and <time datetime> ISO value."""
    dt = datetime.fromisoformat(iso_timestamp.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    delta_sec = int((dt - ref).total_seconds())
    abs_days = abs(delta_sec) // 86400
    absolute = dt.strftime("%b %d, %Y")

    if abs_days < max(1, int(relative_window_days)):
        if abs(delta_sec) < 60:
            label = "just now"
        elif abs(delta_sec) < 3600:
            mins = abs(delta_sec) // 60
            label = f"in {mins}m" if delta_sec > 0 else f"{mins}m ago"
        elif abs(delta_sec) < 86400:
            hrs = abs(delta_sec) // 3600
            label = f"in {hrs}h" if delta_sec > 0 else f"{hrs}h ago"
        else:
            label = f"in {abs_days}d" if delta_sec > 0 else f"{abs_days}d ago"
    else:
        label = absolute

    return {"label": label, "tooltip": absolute, "datetime": dt.isoformat()}
