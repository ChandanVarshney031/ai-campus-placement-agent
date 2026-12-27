"""White-label placement cell tenant configuration validator.

Validates institute branding config (name, primary color, domain, sender email)
and produces isolated tenant metadata for multi-institute deployments.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, List


HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


@dataclass(frozen=True)
class TenantConfig:
    tenant_id: str
    institute_name: str
    primary_color: str
    domain: str
    sender_email: str


def validate_tenant_config(cfg: TenantConfig) -> List[str]:
    """Return a list of validation errors for a white-label tenant config."""
    errors: List[str] = []
    if not cfg.tenant_id.strip():
        errors.append("tenant_id is required.")
    if not cfg.institute_name.strip():
        errors.append("institute_name is required.")
    if not HEX_COLOR_RE.match(cfg.primary_color.strip()):
        errors.append("primary_color must be a 6-digit hex color (e.g., #1A73E8).")
    if "." not in cfg.domain.strip():
        errors.append("domain must be a valid hostname.")
    if "@" not in cfg.sender_email.strip():
        errors.append("sender_email must be a valid email address.")
    return errors


def build_tenant_namespace(tenant_id: str) -> Dict[str, str]:
    """Generate isolated database and storage namespace keys for a tenant."""
    clean = re.sub(r"[^a-z0-9_]", "_", tenant_id.strip().lower())
    return {
        "tenant_id": clean,
        "db_schema": f"tenant_{clean}",
        "storage_prefix": f"tenants/{clean}/",
    }
