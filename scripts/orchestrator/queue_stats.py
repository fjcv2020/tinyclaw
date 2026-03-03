#!/usr/bin/env python3
"""
queue_stats.py

Shows a summary of open issues grouped by S:* labels.

Usage:
    py scripts/orchestrator/queue_stats.py
    py scripts/orchestrator/queue_stats.py --json

Requirements:
    gh CLI authenticated
"""
import json
import subprocess
import sys

REQUIRED_STATES = [
    "S:ready-for-agent",
    "S:queued",
    "S:in-progress",
    "S:in-review",
    "S:stalled",
]


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def fetch_open_issues() -> list[dict]:
    """AC1: read open issues and labels from GitHub CLI."""
    result = run([
        "gh",
        "issue",
        "list",
        "--state",
        "open",
        "--json",
        "number,labels",
    ])
    return json.loads(result.stdout)


def count_states(issues: list[dict]) -> dict[str, int]:
    counts = {state: 0 for state in REQUIRED_STATES}

    for issue in issues:
        for label in issue.get("labels", []):
            name = label.get("name", "")
            if not name.startswith("S:"):
                continue
            counts[name] = counts.get(name, 0) + 1

    return counts


def print_text_stats(counts: dict[str, int]) -> None:
    for state in REQUIRED_STATES:
        print(f"[queue-stats] {state}={counts.get(state, 0)}")

    extra_states = sorted(
        state
        for state in counts
        if state not in REQUIRED_STATES
    )
    for state in extra_states:
        print(f"[queue-stats] {state}={counts[state]}")


def main() -> int:
    json_mode = "--json" in sys.argv
    issues = fetch_open_issues()

    if not issues:
        if json_mode:
            print(json.dumps({state: 0 for state in REQUIRED_STATES}, ensure_ascii=False))
        else:
            print("[queue-stats] no open issues")
        return 0

    counts = count_states(issues)

    if json_mode:
        print(json.dumps(counts, ensure_ascii=False))
        return 0

    print_text_stats(counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
