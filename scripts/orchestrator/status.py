#!/usr/bin/env python3
"""
status.py

Displays the current state of the MetaOS work queue as a table.
Groups open GitHub issues by their S: (state) label.

Usage:
    py scripts/orchestrator/status.py           (table view)
    py scripts/orchestrator/status.py --json    (JSON dump)

Requirements:
    gh CLI authenticated
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
S_LABELS = [
    "S:needs-task-card",
    "S:ready-for-agent",
    "S:queued",
    "S:in-progress",
    "S:in-review",
    "S:stalled",
    "S:blocked",
    "S:verify-pass",
    "S:merged",
]
COL_TITLE = 50
COL_V = 10
COL_R = 6
COL_S = 18


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run(cmd: list[str], capture=True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=capture, text=True)


def detect_repo() -> str:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    url = run(["git", "remote", "get-url", "origin"]).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", url)
    if m:
        return m.group(1)
    raise RuntimeError("Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo")


def label_names(labels: list[dict]) -> list[str]:
    return [lbl["name"] for lbl in labels]


def pick(labels: list[str], prefix: str) -> str:
    for lbl in labels:
        if lbl.startswith(prefix):
            return lbl
    return "—"


def trunc(text: str, width: int) -> str:
    return text[:width - 1] + "…" if len(text) > width else text


def fetch_issues(repo: str) -> list[dict]:
    result = run([
        "gh", "issue", "list",
        "--repo", repo,
        "--state", "open",
        "--json", "number,title,labels",
        "--limit", "100",
    ])
    return json.loads(result.stdout)


def enrich(issues: list[dict]) -> list[dict]:
    enriched = []
    for issue in issues:
        lbls = label_names(issue["labels"])
        enriched.append({
            "number":   issue["number"],
            "title":    issue["title"],
            "vertical": pick(lbls, "V:"),
            "risk":     pick(lbls, "R:"),
            "status":   pick(lbls, "S:"),
            "labels":   lbls,
        })
    return enriched


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def print_table(issues: list[dict]) -> None:
    sep = "-" * (4 + 1 + COL_TITLE + 1 + COL_V + 1 + COL_R + 1 + COL_S)
    header = (
        f"{'#':>4} "
        f"{'Title':<{COL_TITLE}} "
        f"{'Vertical':<{COL_V}} "
        f"{'Risk':<{COL_R}} "
        f"{'Status':<{COL_S}}"
    )
    print(sep)
    print(header)
    print(sep)
    # Group by S: label
    buckets: dict[str, list[dict]] = {}
    for issue in issues:
        s = issue["status"]
        buckets.setdefault(s, []).append(issue)

    # Print in canonical order
    order = S_LABELS + sorted(set(buckets) - set(S_LABELS))
    for s in order:
        group = buckets.get(s, [])
        for item in group:
            print(
                f"{item['number']:>4} "
                f"{trunc(item['title'], COL_TITLE):<{COL_TITLE}} "
                f"{item['vertical']:<{COL_V}} "
                f"{item['risk']:<{COL_R}} "
                f"{item['status']:<{COL_S}}"
            )
    print(sep)
    print(f"Total: {len(issues)} open issue(s)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    json_mode = "--json" in sys.argv

    repo = detect_repo()
    issues = fetch_issues(repo)
    enriched = enrich(issues)

    # AC3: empty queue
    if not enriched:
        if json_mode:
            print("[]")
        else:
            print("[status] No open issues.")
        return 0

    # AC4: JSON dump
    if json_mode:
        print(json.dumps(enriched, indent=2, ensure_ascii=False))
        return 0

    # AC2: table view
    print_table(enriched)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
