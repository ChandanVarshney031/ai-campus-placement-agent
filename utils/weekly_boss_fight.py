"""Weekly-boss fight challenge scaling with escalating difficulty."""
from __future__ import annotations

from typing import Dict


def generate_weekly_boss(week_number: int) -> Dict[str, object]:
    wk = max(1, week_number)
    difficulty = "easy" if wk <= 2 else ("medium" if wk <= 5 else "hard")
    target_hp = 100 + (wk - 1) * 50
    reward_xp = 200 + (wk - 1) * 75
    return {
        "week": wk,
        "difficulty": difficulty,
        "boss_hp": target_hp,
        "reward_xp": reward_xp,
    }
