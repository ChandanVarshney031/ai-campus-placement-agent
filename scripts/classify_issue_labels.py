#!/usr/bin/env python3
"""
Deterministic Issue Title -> Type Label Classifier (#2726)
========================================================
Reads label prefix and keyword rules from `.github/issue-labeler.yml`
(without external dependencies) and returns matched issue type labels.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / ".github" / "issue-labeler.yml"


def load_issue_label_rules(rules_path: Optional[Path] = None) -> Dict[str, Dict[str, List[str]]]:
    """Parses `.github/issue-labeler.yml` using stdlib YAML-subset parsing."""
    target = Path(rules_path) if rules_path else DEFAULT_RULES_PATH
    text = target.read_text(encoding="utf-8")

    rules: Dict[str, Dict[str, List[str]]] = {}
    current_label: Optional[str] = None
    current_section: Optional[str] = None

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(line) - len(line.lstrip(" "))
        if indent == 0 and stripped.endswith(":"):
            current_label = stripped[:-1].strip().strip("\"'")
            rules[current_label] = {"prefixes": [], "keywords": []}
            current_section = None
        elif current_label and indent == 2 and stripped.startswith(("prefixes:", "keywords:")):
            sec, rest = stripped.split(":", 1)
            current_section = sec.strip()
            if rest.strip() == "[]":
                rules[current_label][current_section] = []
        elif current_label and current_section and stripped.startswith("- "):
            val = stripped[2:].strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if val:
                rules[current_label][current_section].append(val.lower())

    return rules


def classify_issue_title(
    title: str,
    rules: Optional[Dict[str, Dict[str, List[str]]]] = None,
) -> List[str]:
    """Returns matching issue labels from title prefixes and keywords."""
    loaded_rules = rules if rules is not None else load_issue_label_rules()
    normalized = " ".join(str(title or "").strip().lower().split())
    if not normalized:
        return []

    # Also inspect title after stripping leading bracketed program tags like [NSoC26]
    stripped_program_prefix = re.sub(r"^(?:\[(?:nsoc\d+|gssoc\d*|hacktoberfest)\]\s*)+", "", normalized).strip()
    candidates = [normalized]
    if stripped_program_prefix and stripped_program_prefix != normalized:
        candidates.append(stripped_program_prefix)

    matched: List[str] = []
    for label, spec in loaded_rules.items():
        prefixes = spec.get("prefixes") or []
        keywords = spec.get("keywords") or []

        hit = any(
            cand.startswith(pref)
            for cand in candidates
            for pref in prefixes
        )
        if not hit:
            for kw in keywords:
                if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", normalized):
                    hit = True
                    break
        if hit and label not in matched:
            matched.append(label)

    return matched


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Classify GitHub issue title into type labels.")
    parser.add_argument("--title", default=None, help="Issue title (defaults to ISSUE_TITLE env var)")
    parser.add_argument("--rules", default=None, help="Path to issue-labeler.yml rules file")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    title = args.title if args.title is not None else os.getenv("ISSUE_TITLE", "")
    rules = load_issue_label_rules(Path(args.rules)) if args.rules else None
    labels = classify_issue_title(title, rules=rules)
    if args.json:
        print(json.dumps({"labels": labels}))
    else:
        print(",".join(labels))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
