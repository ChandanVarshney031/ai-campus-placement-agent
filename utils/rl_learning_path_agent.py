"""Tabular Q-learning agent for adaptive learning-path optimization."""
from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Dict, List, Tuple


@dataclass
class AdaptivePathAgent:
    actions: List[str]
    learning_rate: float = 0.2
    discount: float = 0.9
    epsilon: float = 0.15
    q_table: Dict[Tuple[str, str], float] = field(default_factory=dict)

    def q_value(self, state: str, action: str) -> float:
        return self.q_table.get((state, action), 0.0)

    def choose_action(self, state: str, rng: random.Random | None = None) -> str:
        if not self.actions:
            raise ValueError("actions cannot be empty")
        generator = rng or random
        if generator.random() < self.epsilon:
            return generator.choice(self.actions)
        return max(self.actions, key=lambda a: self.q_value(state, a))

    def update(self, state: str, action: str, reward: float, next_state: str) -> float:
        old = self.q_value(state, action)
        best_next = max((self.q_value(next_state, a) for a in self.actions), default=0.0)
        new_val = old + self.learning_rate * (reward + self.discount * best_next - old)
        self.q_table[(state, action)] = round(new_val, 6)
        return self.q_table[(state, action)]

    def policy_for_state(self, state: str) -> List[Dict[str, object]]:
        ranked = sorted(
            ((a, self.q_value(state, a)) for a in self.actions),
            key=lambda kv: (-kv[1], kv[0]),
        )
        return [{"action": a, "q_value": q} for a, q in ranked]
