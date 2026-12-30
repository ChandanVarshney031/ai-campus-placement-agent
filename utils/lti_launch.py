"""LTI 1.3 launch claim validation and context mapping for Moodle/Canvas embeds."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


ROLE_CLAIM = "https://purl.imsglobal.org/spec/lti/claim/roles"
CONTEXT_CLAIM = "https://purl.imsglobal.org/spec/lti/claim/context"
RESOURCE_LINK_CLAIM = "https://purl.imsglobal.org/spec/lti/claim/resource_link"


@dataclass(frozen=True)
class LtiLaunchContext:
    issuer: str
    subject: str
    context_id: str
    context_title: str
    resource_link_id: str
    roles: List[str]


def parse_lti_claims(claims: Dict[str, object]) -> LtiLaunchContext:
    iss = str(claims.get("iss") or "").strip()
    sub = str(claims.get("sub") or "").strip()
    if not iss or not sub:
        raise ValueError("Missing required LTI claims: iss/sub")
    ctx = claims.get(CONTEXT_CLAIM) or {}
    res = claims.get(RESOURCE_LINK_CLAIM) or {}
    if not isinstance(ctx, dict) or not isinstance(res, dict):
        raise ValueError("Invalid LTI context/resource_link claim format")
    roles_raw = claims.get(ROLE_CLAIM) or []
    roles = [str(r) for r in roles_raw] if isinstance(roles_raw, list) else []
    return LtiLaunchContext(
        issuer=iss,
        subject=sub,
        context_id=str(ctx.get("id") or ""),
        context_title=str(ctx.get("title") or ""),
        resource_link_id=str(res.get("id") or ""),
        roles=roles,
    )


def is_instructor(ctx: LtiLaunchContext) -> bool:
    return any("Instructor" in r or "Administrator" in r for r in ctx.roles)
