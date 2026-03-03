#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REQUIRED_SECTIONS = [
    "## Task Card",
    "**Objetivo**",
    "**Vertical**",
    "**Riesgo**",
    "**Execution Lane**",
    "**Scope permitido**",
    "**NO tocar**",
    "**Acceptance Criteria**",
    "**Cómo probar**",
    "**Definition of Done**",
]

VALID_VERTICALS = {"V:front", "V:backend", "V:agents", "V:infra", "V:docs"}
VALID_RISKS = {"R:low", "R:med", "R:high"}
VALID_LANES = {"metaos", "tinyclaw", "dual", "canary"}


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=capture, text=True)


def detect_repo() -> str:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    result = run(["git", "remote", "get-url", "origin"], capture=True)
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", result.stdout.strip())
    if match:
        return match.group(1)
    raise RuntimeError("Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo")


def load_issue_body(issue_number: str) -> str:
    issue_path = Path(f".metaos/issues/{issue_number}.md")
    if issue_path.exists():
        return issue_path.read_text(encoding="utf-8")

    repo = detect_repo()
    result = run(
        [
            "gh",
            "issue",
            "view",
            str(issue_number),
            "--repo",
            repo,
            "--json",
            "body",
        ],
        capture=True,
    )
    payload = json.loads(result.stdout)
    return str(payload.get("body", ""))


def _extract_value(body: str, label: str) -> str:
    # Supports:
    # **Label**: value
    # **Label**: `value`
    pattern = rf"\*\*{re.escape(label)}\*\*:\s*`?([^\n`]+)`?"
    match = re.search(pattern, body, flags=re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _count_checkboxes_in_section(body: str, section_name: str) -> int:
    section_re = re.compile(rf"{re.escape(section_name)}\s*(.+?)(?:\n## |\Z)", flags=re.DOTALL)
    match = section_re.search(body)
    if not match:
        return 0
    section = match.group(1)
    return len(re.findall(r"^- \[[ xX]\]", section, flags=re.MULTILINE))


def validate_body(body: str) -> list[str]:
    missing = [section for section in REQUIRED_SECTIONS if section not in body]
    risk = _extract_value(body, "Riesgo")
    vertical = _extract_value(body, "Vertical")
    lane = _extract_value(body, "Execution Lane")

    if risk and risk not in VALID_RISKS:
        missing.append("RISK_INVALID:R:low|R:med|R:high")
    if vertical and vertical not in VALID_VERTICALS:
        missing.append("VERTICAL_INVALID:V:front|V:backend|V:agents|V:infra|V:docs")
    if lane and lane not in VALID_LANES:
        missing.append("LANE_INVALID:metaos|tinyclaw|dual|canary")
    if not risk and not re.search(r"R:(low|med|high)", body):
        missing.append("RISK_LABEL:R:low|med|high")
    if not vertical and not re.search(r"V:(front|backend|agents|infra|docs)", body):
        missing.append("VERTICAL_LABEL:V:front|backend|agents|infra|docs")
    if not lane:
        missing.append("EXECUTION_LANE:metaos|tinyclaw|dual|canary")

    ac_checks = _count_checkboxes_in_section(body, "**Acceptance Criteria**")
    if ac_checks < 3:
        missing.append("AC_MIN_CHECKS:3")

    dod_checks = _count_checkboxes_in_section(body, "**Definition of Done**")
    if dod_checks < 2:
        missing.append("DOD_MIN_CHECKS:2")

    if "make verify" not in body and "./scripts/verify.sh" not in body and "scripts/verify.ps1" not in body:
        missing.append("TEST_COMMAND:verify-required")

    return missing


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: validate_task_card.py <issue-number>")
        return 2

    issue_number = sys.argv[1]
    body = load_issue_body(issue_number)
    missing = validate_body(body)
    if missing:
        print("missing required sections:")
        for section in missing:
            print(f"- {section}")
        return 1

    print("task card validation PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
