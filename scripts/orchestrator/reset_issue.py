#!/usr/bin/env python3
"""
reset_issue.py

Resets a GitHub issue state label back to S:ready-for-agent and removes
local feature branches matching feat/<issue_number>-*.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from typing import Callable


Runner = Callable[[list[str], bool, bool], subprocess.CompletedProcess]


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=capture, text=True)


def detect_repo(runner: Runner = run) -> str:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env

    url = runner(["git", "remote", "get-url", "origin"], capture=True).stdout.strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", url)
    if match:
        return match.group(1)
    raise RuntimeError("Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo")


def extract_state_labels(labels: list[str]) -> list[str]:
    return [label for label in labels if label.startswith("S:")]


def parse_feature_branches(branch_list_output: str, issue_number: int) -> list[str]:
    prefix = f"feat/{issue_number}-"
    branches: list[str] = []
    for raw_line in branch_list_output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("*"):
            line = line[1:].strip()
        if line.startswith(prefix):
            branches.append(line)
    return branches


def get_issue_labels(issue_number: int, repo: str, runner: Runner = run) -> list[str]:
    result = runner(
        ["gh", "issue", "view", str(issue_number), "--repo", repo, "--json", "labels"],
        capture=True,
    )
    payload = json.loads(result.stdout)
    return [item["name"] for item in payload.get("labels", [])]


def remove_label(issue_number: int, repo: str, label: str, runner: Runner = run) -> None:
    runner(
        ["gh", "issue", "edit", str(issue_number), "--repo", repo, "--remove-label", label],
        capture=True,
    )


def add_label(issue_number: int, repo: str, label: str, runner: Runner = run) -> None:
    runner(
        ["gh", "issue", "edit", str(issue_number), "--repo", repo, "--add-label", label],
        capture=True,
    )


def find_feature_branches(issue_number: int, runner: Runner = run) -> list[str]:
    pattern = f"feat/{issue_number}-*"
    result = runner(["git", "branch", "--list", pattern], capture=True)
    return parse_feature_branches(result.stdout, issue_number)


def delete_branch(branch: str, runner: Runner = run) -> None:
    runner(["git", "branch", "-D", branch], capture=True)


def reset_issue(issue_number: int, runner: Runner = run) -> dict:
    repo = detect_repo(runner)

    labels = get_issue_labels(issue_number, repo, runner)
    state_labels = extract_state_labels(labels)

    removed_labels: list[str] = []
    for label in state_labels:
        remove_label(issue_number, repo, label, runner)
        removed_labels.append(label)

    add_label(issue_number, repo, "S:ready-for-agent", runner)

    branches = find_feature_branches(issue_number, runner)
    deleted_branches: list[str] = []
    for branch in branches:
        delete_branch(branch, runner)
        deleted_branches.append(branch)

    return {
        "issue": issue_number,
        "repo": repo,
        "removed_labels": removed_labels,
        "added_label": "S:ready-for-agent",
        "deleted_branches": deleted_branches,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Reset issue status labels to S:ready-for-agent and delete local "
            "feat/<issue_number>-* branches."
        )
    )
    parser.add_argument("issue_number", type=int, help="Issue number to reset")
    return parser


def print_summary(summary: dict) -> None:
    print(f"[reset] Issue #{summary['issue']} in {summary['repo']}")
    print(f"[reset] Removed state labels: {summary['removed_labels'] or 'none'}")
    print(f"[reset] Added label: {summary['added_label']}")
    print(f"[reset] Deleted local branches: {summary['deleted_branches'] or 'none'}")


def main() -> int:
    args = build_parser().parse_args()
    summary = reset_issue(args.issue_number)
    print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
