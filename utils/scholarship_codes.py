"""Gift and scholarship access code generation and redemption validator.

Enforces expiry dates, redemption caps, and one-redemption-per-user checks
for NGO, alumni, and CSR sponsored access programs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
import secrets
from typing import Any, Dict, Set


@dataclass
class ScholarshipCode:
    """Batch-generated sponsored access code."""

    code: str
    sponsor_name: str
    expires_on: str  # YYYY-MM-DD
    max_redemptions: int = 1
    redeemed_by: Set[str] = field(default_factory=set)

    def redeem(self, user_id: str, today: date | None = None) -> Dict[str, Any]:
        uid = user_id.strip()
        ref = today or date.today()
        try:
            exp = date.fromisoformat(self.expires_on)
            if ref > exp:
                return {"ok": False, "reason": "code_expired"}
        except ValueError:
            return {"ok": False, "reason": "invalid_expiry"}
        if uid in self.redeemed_by:
            return {"ok": False, "reason": "already_redeemed_by_user"}
        if len(self.redeemed_by) >= max(1, int(self.max_redemptions)):
            return {"ok": False, "reason": "redemption_cap_reached"}
        self.redeemed_by.add(uid)
        return {"ok": True, "code": self.code, "sponsor_name": self.sponsor_name}


def generate_scholarship_code(prefix: str = "SCH") -> str:
    """Generate a unique uppercase scholarship redemption code."""
    clean = "".join(ch for ch in prefix.upper() if ch.isalnum())[:4] or "SCH"
    return f"{clean}-{secrets.token_hex(4).upper()}"
