#!/usr/bin/env python3
"""
validate_policies.py

Minimal policy validation gate for runtime safety.
"""
from __future__ import annotations

import sys
from pathlib import Path

from merge_policy import parse_merge_rules
from policy_runtime import load_worker_policy


def validate_merge_rules(path: Path) -> list[str]:
    issues: list[str] = []
    if not path.exists():
        return [f"missing file: {path}"]
    parsed = parse_merge_rules(path)
    for risk in ("R:low", "R:med", "R:high"):
        cfg = parsed.get(risk)
        if not isinstance(cfg, dict):
            issues.append(f"missing risk config: {risk}")
            continue
        for key in ("require_verify_pass", "require_reviewer_exec_pass", "allow_auto_merge"):
            if key not in cfg:
                issues.append(f"missing key {risk}.{key}")
    return issues


def main() -> int:
    failures: list[str] = []
    try:
        _ = load_worker_policy()
    except Exception as error:
        failures.append(f"budget_limits invalid: {error}")

    failures.extend(validate_merge_rules(Path("policies/merge_rules.yml")))

    if failures:
        print("policy validation failed:")
        for item in failures:
            print(f"- {item}")
        return 1

    print("policy validation PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
