"""DB normalization (1NF/2NF/3NF) checklist evaluator for ER-design practice."""
from __future__ import annotations

from typing import Dict, List


def check_normal_form(
    atomic_values: bool,
    no_partial_dependency: bool,
    no_transitive_dependency: bool,
) -> Dict[str, object]:
    issues: List[str] = []
    if not atomic_values:
        issues.append("Violates 1NF: non-atomic/repeating columns detected.")
        nf = "0NF"
    elif not no_partial_dependency:
        issues.append("Violates 2NF: partial dependency on composite key.")
        nf = "1NF"
    elif not no_transitive_dependency:
        issues.append("Violates 3NF: transitive dependency on non-key column.")
        nf = "2NF"
    else:
        nf = "3NF"
    return {"highest_normal_form": nf, "issues": issues}
