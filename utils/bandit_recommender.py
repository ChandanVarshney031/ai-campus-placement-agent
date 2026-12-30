"""Multi-armed bandit recommender (UCB1 & epsilon-greedy) for exploration/exploitation."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, List


@dataclass
class ArmStats:
    arm_id: str
    pulls: int = 0
    total_reward: float = 0.0

    def mean_reward(self) -> float:
        return self.total_reward / self.pulls if self.pulls > 0 else 0.0


@dataclass
class UCB1Bandit:
    arms: Dict[str, ArmStats] = field(default_factory=dict)

    def register_arm(self, arm_id: str) -> None:
        self.arms.setdefault(arm_id, ArmStats(arm_id=arm_id))

    def select_arm(self) -> str:
        if not self.arms:
            raise ValueError("No arms registered")
        unpulled = [a.arm_id for a in self.arms.values() if a.pulls == 0]
        if unpulled:
            return sorted(unpulled)[0]
        total_pulls = sum(a.pulls for a in self.arms.values())
        return max(
            self.arms.values(),
            key=lambda a: a.mean_reward() + math.sqrt(2.0 * math.log(total_pulls) / a.pulls),
        ).arm_id

    def update(self, arm_id: str, reward: float) -> ArmStats:
        arm = self.arms.setdefault(arm_id, ArmStats(arm_id=arm_id))
        arm.pulls += 1
        arm.total_reward += reward
        return arm

    def summary(self) -> List[Dict[str, object]]:
        return [
            {"arm_id": a.arm_id, "pulls": a.pulls, "mean_reward": round(a.mean_reward(), 4)}
            for a in sorted(self.arms.values(), key=lambda x: -x.mean_reward())
        ]
