"""Generic multi-step wizard state persistence and resume-banner helpers.

Saves step progress keyed by user+flow so onboarding, mock-interview setup,
and scholarship wizards can resume after navigation or reload.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict


@dataclass
class FlowProgress:
    """Persisted progress snapshot for a multi-step wizard flow."""

    flow_id: str
    current_step: int
    total_steps: int
    data: Dict[str, Any] = field(default_factory=dict)
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def is_complete(self) -> bool:
        return self.current_step >= self.total_steps

    def resume_banner(self) -> str:
        if self.is_complete:
            return ""
        return f"Continue where you left off — Step {self.current_step} of {self.total_steps}."

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["is_complete"] = self.is_complete
        payload["resume_banner"] = self.resume_banner()
        return payload
