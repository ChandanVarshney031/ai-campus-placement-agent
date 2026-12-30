"""Placement cell KPI exportable report generator for colleges and TPOs.

Aggregates cohort-level placement metrics (placed count, placement rate,
median/average CTC, company mix, eligibility-vs-registered ratio) and compares
against institutional targets.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from statistics import median
from typing import Any, Dict, List


@dataclass(frozen=True)
class StudentOutcome:
    """Anonymized cohort outcome record for KPI aggregation."""

    student_id: str
    eligible: bool
    registered: bool
    placed: bool
    ctc_lpa: float = 0.0
    company: str = ""
    department: str = "General"


@dataclass(frozen=True)
class KPITargets:
    """Institutional target thresholds for a placement cycle."""

    target_placement_rate_pct: float = 80.0
    target_median_ctc_lpa: float = 6.0
    target_registration_rate_pct: float = 90.0


@dataclass(frozen=True)
class PlacementKPIReport:
    """Structured cohort KPI report suitable for PDF/CSV export."""

    college_name: str
    cohort_label: str
    total_students: int
    eligible_count: int
    registered_count: int
    placed_count: int
    placement_rate_pct: float
    registration_rate_pct: float
    median_ctc_lpa: float
    avg_ctc_lpa: float
    company_mix: Dict[str, int]
    target_status: Dict[str, bool]
    consent_verified: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def generate_kpi_report(
    college_name: str,
    cohort_label: str,
    outcomes: List[StudentOutcome],
    targets: KPITargets | None = None,
    consent_verified: bool = True,
) -> PlacementKPIReport:
    """Compute a cohort-level placement KPI report against institutional targets."""
    active_targets = targets or KPITargets()
    total = len(outcomes)
    eligible = [o for o in outcomes if o.eligible]
    registered = [o for o in eligible if o.registered]
    placed = [o for o in registered if o.placed]

    placement_rate = (len(placed) / len(eligible) * 100.0) if eligible else 0.0
    registration_rate = (len(registered) / len(eligible) * 100.0) if eligible else 0.0

    ctcs = [float(o.ctc_lpa) for o in placed if o.ctc_lpa > 0]
    med_ctc = float(median(ctcs)) if ctcs else 0.0
    avg_ctc = (sum(ctcs) / len(ctcs)) if ctcs else 0.0

    company_mix: Dict[str, int] = {}
    for o in placed:
        name = o.company.strip() or "Undisclosed"
        company_mix[name] = company_mix.get(name, 0) + 1

    target_status = {
        "placement_rate_met": placement_rate >= active_targets.target_placement_rate_pct,
        "median_ctc_met": med_ctc >= active_targets.target_median_ctc_lpa,
        "registration_rate_met": registration_rate >= active_targets.target_registration_rate_pct,
    }

    return PlacementKPIReport(
        college_name=college_name.strip(),
        cohort_label=cohort_label.strip(),
        total_students=total,
        eligible_count=len(eligible),
        registered_count=len(registered),
        placed_count=len(placed),
        placement_rate_pct=round(placement_rate, 2),
        registration_rate_pct=round(registration_rate, 2),
        median_ctc_lpa=round(med_ctc, 2),
        avg_ctc_lpa=round(avg_ctc, 2),
        company_mix=dict(sorted(company_mix.items(), key=lambda kv: (-kv[1], kv[0]))),
        target_status=target_status,
        consent_verified=bool(consent_verified),
    )


def format_kpi_markdown(report: PlacementKPIReport) -> str:
    """Render a placement KPI report as a clean Markdown summary."""
    lines = [
        f"# Placement Cell KPI Report — {report.college_name} ({report.cohort_label})",
        "",
        f"- **Total Students:** {report.total_students}",
        f"- **Eligible / Registered / Placed:** {report.eligible_count} / {report.registered_count} / {report.placed_count}",
        f"- **Placement Rate:** {report.placement_rate_pct}%",
        f"- **Registration Rate:** {report.registration_rate_pct}%",
        f"- **Median / Avg CTC:** {report.median_ctc_lpa} / {report.avg_ctc_lpa} LPA",
        "",
        "## Company Mix",
    ]
    for company, count in report.company_mix.items():
        lines.append(f"- {company}: {count}")
    return "\n".join(lines)
