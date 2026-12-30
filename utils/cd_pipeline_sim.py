"""Continuous-delivery pipeline stage simulator."""
from __future__ import annotations

from typing import Dict, List


DEFAULT_STAGES = ("build", "unit_test", "security_scan", "staging_deploy", "prod_deploy")


def run_cd_simulation(failing_stage: str | None = None) -> Dict[str, object]:
    results: List[Dict[str, str]] = []
    status = "success"
    for stage in DEFAULT_STAGES:
        if failing_stage and stage == failing_stage:
            results.append({"stage": stage, "status": "failed"})
            status = "failed"
            break
        results.append({"stage": stage, "status": "passed"})
    return {"overall_status": status, "stages": results}
