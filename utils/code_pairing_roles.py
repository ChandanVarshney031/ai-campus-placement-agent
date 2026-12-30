"""Code-pairing workflow managing driver/navigator role rotation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass
class PairingSession:
    driver_id: str
    navigator_id: str
    turn_minutes: int = 15
    rotations: int = 0

    def swap_roles(self) -> Dict[str, object]:
        self.driver_id, self.navigator_id = self.navigator_id, self.driver_id
        self.rotations += 1
        return {
            "driver_id": self.driver_id,
            "navigator_id": self.navigator_id,
            "rotations": self.rotations,
        }
