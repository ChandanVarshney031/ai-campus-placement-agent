"""Mental-math and speed-arithmetic trainer for quantitative aptitude sections.

Provides operation-tagged drill generation (percentages, ratios, averages,
approximations), adaptive difficulty progression, speed-vs-accuracy scoring,
and daily 5-minute workout summaries.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import random
from typing import Any, Dict, List, Optional


OPERATIONS = ("percentage", "ratio", "average", "approximation")


@dataclass(frozen=True)
class ArithmeticProblem:
    """Single generated mental-math drill problem."""

    problem_id: str
    operation: str
    difficulty: int  # 1=easy, 2=medium, 3=hard
    prompt: str
    expected_answer: float
    tolerance: float = 0.1

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DrillAttempt:
    """Student attempt on one arithmetic problem."""

    problem: ArithmeticProblem
    user_answer: float
    elapsed_seconds: float

    @property
    def is_correct(self) -> bool:
        return abs(float(self.user_answer) - self.problem.expected_answer) <= self.problem.tolerance


def generate_problem(
    operation: str,
    difficulty: int = 1,
    seed: Optional[int] = None,
) -> ArithmeticProblem:
    """Generate a single operation-tagged mental-math problem."""
    op = operation.strip().lower()
    if op not in OPERATIONS:
        op = "percentage"
    diff = max(1, min(3, int(difficulty)))
    rng = random.Random(seed)
    pid = f"{op[:3]}-d{diff}-{rng.randint(1000, 9999)}"

    if op == "percentage":
        base = rng.randint(40, 200 * diff)
        pct = rng.choice([5, 10, 12, 15, 20, 25, 30] if diff == 1 else [7, 12, 15, 18, 24, 35, 45])
        ans = round(base * pct / 100.0, 2)
        return ArithmeticProblem(pid, op, diff, f"What is {pct}% of {base}?", ans, 0.05)

    if op == "ratio":
        a = rng.randint(2, 6 * diff)
        b = rng.randint(2, 6 * diff)
        mult = rng.randint(3, 10 * diff)
        total = (a + b) * mult
        ans = float(a * mult)
        return ArithmeticProblem(pid, op, diff, f"Split {total} in ratio {a}:{b}. What is the first share?", ans, 0.05)

    if op == "average":
        count = 3 if diff == 1 else (4 if diff == 2 else 5)
        nums = [rng.randint(10, 50 * diff) for _ in range(count)]
        ans = round(sum(nums) / count, 2)
        nums_str = ", ".join(str(n) for n in nums)
        return ArithmeticProblem(pid, op, diff, f"Compute the average of: {nums_str}", ans, 0.1)

    x = rng.randint(100, 400 * diff)
    y = rng.randint(100, 400 * diff)
    ans = float(x + y)
    return ArithmeticProblem(pid, "approximation", diff, f"Estimate {x} + {y} to the nearest integer.", ans, 5.0 * diff)


def evaluate_workout(attempts: List[DrillAttempt]) -> Dict[str, Any]:
    """Compute speed-vs-accuracy balance and per-operation weakness stats."""
    if not attempts:
        return {
            "total": 0,
            "correct": 0,
            "accuracy_pct": 0.0,
            "avg_seconds": 0.0,
            "speed_accuracy_index": 0.0,
            "by_operation": {},
            "weakest_operation": None,
        }

    by_op: Dict[str, Dict[str, Any]] = {}
    total_correct = 0
    total_time = 0.0

    for att in attempts:
        op = att.problem.operation
        if op not in by_op:
            by_op[op] = {"total": 0, "correct": 0, "time": 0.0}
        by_op[op]["total"] += 1
        by_op[op]["time"] += max(0.1, float(att.elapsed_seconds))
        total_time += max(0.1, float(att.elapsed_seconds))
        if att.is_correct:
            by_op[op]["correct"] += 1
            total_correct += 1

    op_summary: Dict[str, Dict[str, float]] = {}
    for op, stats in by_op.items():
        acc = (stats["correct"] / stats["total"]) * 100.0
        avg_t = stats["time"] / stats["total"]
        op_summary[op] = {
            "accuracy_pct": round(acc, 1),
            "avg_seconds": round(avg_t, 2),
        }

    overall_acc = (total_correct / len(attempts)) * 100.0
    avg_sec = total_time / len(attempts)
    speed_factor = min(1.0, 10.0 / max(1.0, avg_sec))
    sai = round(overall_acc * (0.7 + 0.3 * speed_factor), 2)
    weakest = min(op_summary.items(), key=lambda kv: kv[1]["accuracy_pct"])[0]

    return {
        "total": len(attempts),
        "correct": total_correct,
        "accuracy_pct": round(overall_acc, 1),
        "avg_seconds": round(avg_sec, 2),
        "speed_accuracy_index": sai,
        "by_operation": op_summary,
        "weakest_operation": weakest,
    }
