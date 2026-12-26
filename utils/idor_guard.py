"""Per-user ownership authorization guard for report/resume downloads (#2764)."""

from __future__ import annotations

import hmac
from typing import Optional


class ResourceAccessDeniedError(PermissionError):
    """Raised when a user attempts to access another user's resource."""


def is_resource_owner(requester_id: Optional[str], owner_id: Optional[str], *, is_admin: bool = False) -> bool:
    """Constant-time check verifying `requester_id` owns `owner_id` (or is an admin)."""
    if is_admin:
        return True
    if not requester_id or not owner_id:
        return False
    return hmac.compare_digest(str(requester_id), str(owner_id))


def assert_resource_owner(requester_id: Optional[str], owner_id: Optional[str], *, is_admin: bool = False) -> None:
    """Fail-closed ownership guard raising ResourceAccessDeniedError on mismatch."""
    if not is_resource_owner(requester_id, owner_id, is_admin=is_admin):
        raise ResourceAccessDeniedError("You do not have permission to access this resource.")
