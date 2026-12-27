"""
AST-Based Mutation Testing Engine for Scoring & Parsing Modules (#2440)
=======================================================================
Introduces deterministic single-site AST mutations across targeted Python
modules, runs the mapped test suite in isolated subprocesses within strict
per-mutant and total-run time budgets, computes the mutation score, and reports
all surviving mutants with exact file path, line number, and snippet diff.
"""

from __future__ import annotations

import ast
import copy
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

DEFAULT_TARGET_CONFIG: Tuple[Dict[str, Any], ...] = (
    {
        "module": "utils/score_consistency.py",
        "tests": ["tests/test_score_consistency.py"],
        "category": "scoring",
    },
    {
        "module": "utils/ai_score_range_validator.py",
        "tests": ["tests/test_ai_score_range_validator.py"],
        "category": "scoring",
    },
    {
        "module": "utils/resume_heading_normalizer.py",
        "tests": ["tests/test_resume_heading_normalization_2073.py"],
        "category": "parsing",
    },
    {
        "module": "utils/resume_section_parser.py",
        "tests": [
            "tests/test_resume_heading_normalization_2073.py",
            "tests/test_resume_fixtures_1991.py",
        ],
        "category": "parsing",
    },
    {
        "module": "utils/resume_section_completeness.py",
        "tests": ["tests/test_resume_fixtures_1991.py"],
        "category": "parsing",
    },
)

DEFAULT_PER_MUTANT_TIMEOUT_SECONDS = 8.0
DEFAULT_MAX_TOTAL_SECONDS = 120.0
DEFAULT_MAX_MUTANTS_PER_MODULE = 40


@dataclass(frozen=True)
class MutantCandidate:
    """Represents a single reversible AST mutation inside a source module."""

    mutant_id: str
    file: str
    line: int
    col: int
    operator: str
    original_line: str
    mutated_line: str
    mutated_source: str
    category: str = ""
    tests: Tuple[str, ...] = ()


def load_mutation_config(
    pyproject_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """Load mutation target modules, test mappings, and time budget from pyproject.toml."""
    path = pyproject_path or (REPO_ROOT / "pyproject.toml")
    defaults: Dict[str, Any] = {
        "targets": [dict(t) for t in DEFAULT_TARGET_CONFIG],
        "max_total_seconds": DEFAULT_MAX_TOTAL_SECONDS,
        "per_mutant_timeout_seconds": DEFAULT_PER_MUTANT_TIMEOUT_SECONDS,
        "max_mutants_per_module": DEFAULT_MAX_MUTANTS_PER_MODULE,
        "baseline_score_pct": 0.0,
    }
    if not path.exists():
        return defaults

    try:
        parsed = tomllib.loads(path.read_text(encoding="utf-8"))
        tool_cfg = parsed.get("tool", {}).get("mutation", {})
        if not isinstance(tool_cfg, dict) or not tool_cfg:
            return defaults
        raw_targets = tool_cfg.get("targets")
        if isinstance(raw_targets, list) and raw_targets:
            defaults["targets"] = [
                {
                    "module": str(item["module"]),
                    "tests": [str(t) for t in item.get("tests", [])],
                    "category": str(item.get("category", "")),
                }
                for item in raw_targets
                if isinstance(item, dict) and item.get("module")
            ]
        for num_key in (
            "max_total_seconds",
            "per_mutant_timeout_seconds",
            "baseline_score_pct",
        ):
            if num_key in tool_cfg:
                defaults[num_key] = float(tool_cfg[num_key])
        if "max_mutants_per_module" in tool_cfg:
            defaults["max_mutants_per_module"] = int(tool_cfg["max_mutants_per_module"])
    except Exception:
        pass
    return defaults


def _swap_cmp_op(op: ast.cmpop) -> Optional[Tuple[str, ast.cmpop]]:
    if isinstance(op, ast.Lt):
        return "cmp_lt_to_lte", ast.LtE()
    if isinstance(op, ast.LtE):
        return "cmp_lte_to_lt", ast.Lt()
    if isinstance(op, ast.Gt):
        return "cmp_gt_to_gte", ast.GtE()
    if isinstance(op, ast.GtE):
        return "cmp_gte_to_gt", ast.Gt()
    if isinstance(op, ast.Eq):
        return "cmp_eq_to_neq", ast.NotEq()
    if isinstance(op, ast.NotEq):
        return "cmp_neq_to_eq", ast.Eq()
    if isinstance(op, ast.In):
        return "cmp_in_to_not_in", ast.NotIn()
    if isinstance(op, ast.NotIn):
        return "cmp_not_in_to_in", ast.In()
    return None


def _swap_bin_op(op: ast.operator) -> Optional[Tuple[str, ast.operator]]:
    if isinstance(op, ast.Add):
        return "arith_add_to_sub", ast.Sub()
    if isinstance(op, ast.Sub):
        return "arith_sub_to_add", ast.Add()
    if isinstance(op, ast.Mult):
        return "arith_mul_to_div", ast.Div()
    if isinstance(op, ast.FloorDiv):
        return "arith_floordiv_to_truediv", ast.Div()
    return None


def _collect_function_lines(tree: ast.AST) -> set[int]:
    """Return 1-based line numbers occurring inside `def` / `async def` bodies."""
    func_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = getattr(node, "lineno", None)
            end = getattr(node, "end_lineno", start)
            if isinstance(start, int) and isinstance(end, int):
                for ln in range(start, end + 1):
                    func_lines.add(ln)
    return func_lines


def generate_mutants_for_source(
    source_text: str,
    rel_file: str,
    *,
    category: str = "",
    tests: Sequence[str] = (),
    max_mutants: int = DEFAULT_MAX_MUTANTS_PER_MODULE,
) -> List[MutantCandidate]:
    """Generate syntax-valid single-site AST mutants within function bodies of `source_text`."""
    tree = ast.parse(source_text, filename=rel_file)
    orig_lines = source_text.splitlines()
    func_lines = _collect_function_lines(tree)

    # Identify indices of nodes reachable inside function bodies (skip module-level constants/schemas)
    mutation_specs: List[Tuple[int, int, str, Callable[[ast.AST], None]]] = []

    for idx, node in enumerate(ast.walk(tree)):
        lineno = getattr(node, "lineno", None)
        col = getattr(node, "col_offset", 0)
        if not isinstance(lineno, int) or lineno not in func_lines:
            continue

        if isinstance(node, ast.Compare) and node.ops:
            swapped = _swap_cmp_op(node.ops[0])
            if swapped:
                op_name, new_op = swapped

                def _apply_cmp(cloned_tree: ast.AST, target_idx: int = idx, rep: ast.cmpop = new_op) -> None:
                    n = list(ast.walk(cloned_tree))[target_idx]
                    assert isinstance(n, ast.Compare)
                    n.ops[0] = copy.deepcopy(rep)

                mutation_specs.append((lineno, col, op_name, _apply_cmp))

        elif isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):

                def _apply_and(cloned_tree: ast.AST, target_idx: int = idx) -> None:
                    n = list(ast.walk(cloned_tree))[target_idx]
                    assert isinstance(n, ast.BoolOp)
                    n.op = ast.Or()

                mutation_specs.append((lineno, col, "bool_and_to_or", _apply_and))
            elif isinstance(node.op, ast.Or):

                def _apply_or(cloned_tree: ast.AST, target_idx: int = idx) -> None:
                    n = list(ast.walk(cloned_tree))[target_idx]
                    assert isinstance(n, ast.BoolOp)
                    n.op = ast.And()

                mutation_specs.append((lineno, col, "bool_or_to_and", _apply_or))

        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):

            def _apply_unot(cloned_tree: ast.AST, target_idx: int = idx) -> None:
                parent_map = {}
                target_node = list(ast.walk(cloned_tree))[target_idx]
                for p in ast.walk(cloned_tree):
                    for child in ast.iter_child_nodes(p):
                        parent_map[child] = p
                assert isinstance(target_node, ast.UnaryOp)
                replacement = ast.copy_location(target_node.operand, target_node)
                parent = parent_map.get(target_node)
                if parent is None:
                    return
                for field, value in ast.iter_fields(parent):
                    if value is target_node:
                        setattr(parent, field, replacement)
                    elif isinstance(value, list):
                        for pos, elem in enumerate(value):
                            if elem is target_node:
                                value[pos] = replacement

            mutation_specs.append((lineno, col, "bool_remove_not", _apply_unot))

        elif isinstance(node, ast.BinOp):
            swapped_bin = _swap_bin_op(node.op)
            if swapped_bin:
                op_name, new_bin_op = swapped_bin

                def _apply_bin(cloned_tree: ast.AST, target_idx: int = idx, rep: ast.operator = new_bin_op) -> None:
                    n = list(ast.walk(cloned_tree))[target_idx]
                    assert isinstance(n, ast.BinOp)
                    n.op = copy.deepcopy(rep)

                mutation_specs.append((lineno, col, op_name, _apply_bin))

        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            inverted = not node.value

            def _apply_bool_const(cloned_tree: ast.AST, target_idx: int = idx, val: bool = inverted) -> None:
                n = list(ast.walk(cloned_tree))[target_idx]
                assert isinstance(n, ast.Constant)
                n.value = val

            mutation_specs.append((lineno, col, "const_invert_bool", _apply_bool_const))

        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)
            and abs(node.value) <= 1000
        ):
            shifted = node.value + 1

            def _apply_int_shift(cloned_tree: ast.AST, target_idx: int = idx, val: int = shifted) -> None:
                n = list(ast.walk(cloned_tree))[target_idx]
                assert isinstance(n, ast.Constant)
                n.value = val

            mutation_specs.append((lineno, col, "const_int_plus_one", _apply_int_shift))

    # Deterministic spread across line numbers if exceeding cap
    mutation_specs.sort(key=lambda item: (item[0], item[1], item[2]))
    if max_mutants > 0 and len(mutation_specs) > max_mutants:
        step = len(mutation_specs) / float(max_mutants)
        mutation_specs = [mutation_specs[int(i * step)] for i in range(max_mutants)]

    candidates: List[MutantCandidate] = []
    seen_sources: set[str] = set()
    stem = pathlib.Path(rel_file).stem

    for seq, (lineno, col, op_name, mutator_fn) in enumerate(mutation_specs, start=1):
        cloned = copy.deepcopy(tree)
        mutator_fn(cloned)
        ast.fix_missing_locations(cloned)
        try:
            mutated_source = ast.unparse(cloned)
        except Exception:
            continue
        if mutated_source == source_text or mutated_source in seen_sources:
            continue
        seen_sources.add(mutated_source)

        orig_snippet = (
            orig_lines[lineno - 1].strip() if 0 < lineno <= len(orig_lines) else ""
        )
        mut_snippet = _extract_changed_line(orig_lines, mutated_source.splitlines(), lineno, op_name)
        candidates.append(
            MutantCandidate(
                mutant_id=f"{stem}:{lineno}:{op_name}:{seq}",
                file=rel_file,
                line=lineno,
                col=col,
                operator=op_name,
                original_line=orig_snippet[:140],
                mutated_line=mut_snippet[:140],
                mutated_source=mutated_source,
                category=category,
                tests=tuple(tests),
            )
        )
    return candidates


def _extract_changed_line(
    orig_lines: List[str],
    mut_lines: List[str],
    approx_line: int,
    op_name: str,
) -> str:
    target = orig_lines[approx_line - 1].strip() if 0 < approx_line <= len(orig_lines) else ""
    for m_ln in mut_lines:
        stripped = m_ln.strip()
        if stripped and stripped != target and any(tok in stripped for tok in target.split()[:2]):
            return stripped
    return f"({op_name} near line {approx_line})"


def _build_test_runner_code(
    repo_root: pathlib.Path,
    mut_file: pathlib.Path,
    module_dotted_name: str,
    test_files: Sequence[str],
) -> str:
    """
    Pre-load the mutated module into `sys.modules` before executing tests so even
    test files that manipulate `sys.path` evaluate against the mutated code.
    """
    tests_json = json.dumps(list(test_files))
    parent_pkg = module_dotted_name.rsplit(".", 1)[0] if "." in module_dotted_name else ""
    return f"""
import importlib
import importlib.util
import pathlib
import sys
import unittest

sys.path.insert(0, {str(repo_root)!r})

if {parent_pkg!r}:
    pkg = importlib.import_module({parent_pkg!r})
else:
    pkg = None

spec = importlib.util.spec_from_file_location({module_dotted_name!r}, {str(mut_file)!r})
mut_mod = importlib.util.module_from_spec(spec)
sys.modules[{module_dotted_name!r}] = mut_mod
spec.loader.exec_module(mut_mod)
if pkg is not None:
    setattr(pkg, {module_dotted_name.rsplit(".", 1)[-1]!r}, mut_mod)

test_paths = {tests_json}
loader = unittest.TestLoader()
suite = unittest.TestSuite()
plain_funcs = []

for idx, rel in enumerate(test_paths):
    p = pathlib.Path({str(repo_root)!r}) / rel
    mod_name = f"_mut_test_{{idx}}_{{p.stem}}"
    tspec = importlib.util.spec_from_file_location(mod_name, p)
    mod = importlib.util.module_from_spec(tspec)
    tspec.loader.exec_module(mod)
    suite.addTests(loader.loadTestsFromModule(mod))
    for attr in dir(mod):
        if attr.startswith("test_") and callable(getattr(mod, attr)):
            plain_funcs.append(getattr(mod, attr))

result = unittest.TextTestRunner(verbosity=0, failfast=True).run(suite)
if not result.wasSuccessful():
    sys.exit(1)

for fn in plain_funcs:
    fn()
"""


def _evaluate_mutant_in_subprocess(
    candidate: MutantCandidate,
    repo_root: pathlib.Path,
    timeout_seconds: float,
) -> str:
    """
    Execute mapped tests against one mutated module in a fresh isolated temporary
    module path and subprocess. Returns 'killed', 'survived', or 'timeout'.
    """
    module_dotted_name = (
        candidate.file[:-3].replace("/", ".")
        if candidate.file.endswith(".py")
        else candidate.file.replace("/", ".")
    )
    with tempfile.TemporaryDirectory(prefix="mut_") as tmp_dir:
        mut_file = pathlib.Path(tmp_dir) / pathlib.Path(candidate.file).name
        mut_file.write_text(candidate.mutated_source, encoding="utf-8")

        runner_code = _build_test_runner_code(
            repo_root,
            mut_file,
            module_dotted_name,
            candidate.tests,
        )
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env.setdefault("FLASK_SECRET_KEY", "mutation-test-runner-key-placeholder")
        env.setdefault("RATE_LIMIT_ENABLED", "false")
        try:
            proc = subprocess.run(
                [sys.executable, "-c", runner_code],
                cwd=str(repo_root),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout_seconds,
            )
            return "killed" if proc.returncode != 0 else "survived"
        except subprocess.TimeoutExpired:
            return "timeout"


def run_mutation_suite(
    *,
    repo_root: pathlib.Path = REPO_ROOT,
    targets: Optional[Sequence[Dict[str, Any]]] = None,
    max_mutants_per_module: Optional[int] = None,
    per_mutant_timeout_seconds: Optional[float] = None,
    max_total_seconds: Optional[float] = None,
    baseline_score_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """Run AST mutation testing over targeted modules and return structured results."""
    cfg = load_mutation_config(repo_root / "pyproject.toml")
    active_targets = list(targets) if targets is not None else list(cfg["targets"])
    cap_per_mod = int(
        max_mutants_per_module if max_mutants_per_module is not None else cfg["max_mutants_per_module"]
    )
    per_timeout = float(
        per_mutant_timeout_seconds
        if per_mutant_timeout_seconds is not None
        else cfg["per_mutant_timeout_seconds"]
    )
    total_budget = float(
        max_total_seconds if max_total_seconds is not None else cfg["max_total_seconds"]
    )
    baseline = float(
        baseline_score_pct if baseline_score_pct is not None else cfg.get("baseline_score_pct", 0.0)
    )

    started_at = time.monotonic()
    budget_exhausted = False
    killed = 0
    survived = 0
    timeouts = 0
    total_tested = 0
    per_module_stats: List[Dict[str, Any]] = []
    surviving_mutants: List[Dict[str, Any]] = []

    for target in active_targets:
        rel_mod = str(target["module"])
        test_list = [str(t) for t in target.get("tests", [])]
        cat = str(target.get("category", ""))
        mod_path = repo_root / rel_mod
        if not mod_path.exists() or not test_list:
            continue

        src = mod_path.read_text(encoding="utf-8")
        candidates = generate_mutants_for_source(
            src,
            rel_mod,
            category=cat,
            tests=test_list,
            max_mutants=cap_per_mod,
        )

        mod_killed = 0
        mod_survived = 0
        mod_timeouts = 0

        for cand in candidates:
            if (time.monotonic() - started_at) >= total_budget:
                budget_exhausted = True
                break
            outcome = _evaluate_mutant_in_subprocess(cand, repo_root, per_timeout)
            total_tested += 1
            if outcome == "killed":
                killed += 1
                mod_killed += 1
            elif outcome == "timeout":
                timeouts += 1
                mod_timeouts += 1
            else:
                survived += 1
                mod_survived += 1
                surviving_mutants.append(
                    {
                        "mutant_id": cand.mutant_id,
                        "file": cand.file,
                        "line": cand.line,
                        "operator": cand.operator,
                        "category": cand.category,
                        "original_line": cand.original_line,
                    }
                )

        mod_total = mod_killed + mod_survived + mod_timeouts
        mod_detected = mod_killed + mod_timeouts
        mod_score = round((mod_detected / mod_total) * 100.0, 1) if mod_total > 0 else 0.0
        per_module_stats.append(
            {
                "module": rel_mod,
                "category": cat,
                "tests": test_list,
                "total": mod_total,
                "killed": mod_killed,
                "timeouts": mod_timeouts,
                "survived": mod_survived,
                "mutation_score_pct": mod_score,
            }
        )
        if budget_exhausted:
            break

    elapsed_seconds = round(time.monotonic() - started_at, 2)
    detected_total = killed + timeouts
    mutation_score_pct = (
        round((detected_total / total_tested) * 100.0, 1) if total_tested > 0 else 0.0
    )

    return {
        "total_mutants": total_tested,
        "killed": killed,
        "timeouts": timeouts,
        "survived": survived,
        "mutation_score_pct": mutation_score_pct,
        "baseline_score_pct": baseline,
        "delta_vs_baseline": round(mutation_score_pct - baseline, 1),
        "elapsed_seconds": elapsed_seconds,
        "max_total_seconds": total_budget,
        "budget_exhausted": budget_exhausted,
        "modules": per_module_stats,
        "surviving_mutants": surviving_mutants,
    }


def format_mutation_report_markdown(report: Dict[str, Any]) -> str:
    """Format mutation score, per-module stats, and surviving mutants as Markdown."""
    lines: List[str] = [
        "## Mutation Testing Report (Scoring & Resume Parsing)",
        "",
        f"- **Mutation Score:** `{report['mutation_score_pct']}%` "
        f"({report['killed']} killed + {report['timeouts']} timeouts / {report['total_mutants']} tested)",
        f"- **Baseline Score:** `{report['baseline_score_pct']}%` "
        f"(delta: `{report['delta_vs_baseline']:+.1f}%`)",
        f"- **Elapsed Time:** `{report['elapsed_seconds']}s` "
        f"(limit: `{report['max_total_seconds']}s`, budget_exhausted: `{report['budget_exhausted']}`)",
        "",
        "### Module Breakdown",
        "",
        "| Module | Category | Mutants | Killed | Survived | Mutation Score |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for mod in report.get("modules", []):
        lines.append(
            f"| `{mod['module']}` | {mod.get('category') or '-'} | "
            f"{mod['total']} | {mod['killed']} | {mod['survived']} | "
            f"{mod['mutation_score_pct']}% |"
        )

    survivors = report.get("surviving_mutants", [])
    lines.extend(["", f"### Surviving Mutants ({len(survivors)})", ""])
    if not survivors:
        lines.append("No surviving mutants detected in this run.")
    else:
        lines.append("| File | Line | Operator | Source Line |")
        lines.append("| :--- | :---: | :--- | :--- |")
        for surv in survivors:
            snippet = str(surv.get("original_line") or "").replace("|", "\\|")
            lines.append(
                f"| `{surv['file']}` | L{surv['line']} | `{surv['operator']}` | `{snippet}` |"
            )

    lines.append("")
    return "\n".join(lines)
