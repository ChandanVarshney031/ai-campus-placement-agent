"""White-label tenant control-plane registry and lifecycle helpers.

Tracks tenant records, per-tenant feature flags, renewal dates, and safe
offboarding export manifests.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class TenantControlRecord:
    """Control-plane record representing one white-label institutional tenant."""

    tenant_id: str
    institute_name: str
    domain: str
    active: bool = True
    renewal_date: str = ""
    feature_flags: Dict[str, bool] = field(default_factory=dict)
    active_students: int = 0

    def set_flag(self, flag_name: str, enabled: bool) -> None:
        self.feature_flags[flag_name.strip().lower()] = bool(enabled)

    def build_offboarding_manifest(self) -> Dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "institute_name": self.institute_name,
            "export_tables": ["users", "resumes", "analyses", "tracker_items"],
            "active": False,
        }

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
