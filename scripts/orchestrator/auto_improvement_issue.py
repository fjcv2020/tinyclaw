#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import re
from pathlib import Path

try:
    from scripts.orchestrator.planner_common import detect_repo, list_open_issues, load_json, run, utc_now
except ImportError:  # pragma: no cover
    from planner_common import detect_repo, list_open_issues, load_json, run, utc_now


def summarize_failures(summary: dict) -> tuple[list[str], list[str]]:
    actionable: list[str] = []
    notes: list[str] = []
    for step in summary.get("steps", []):
        if not isinstance(step, dict):
            continue
        name = str(step.get("name", "unknown"))
        if step.get("skipped"):
            notes.append(f"`{name}` skipped: {step.get('skip_reason', 'no reason')}")
            continue
        if not step.get("ok", False):
            actionable.append(f"`{name}` failed (exit={step.get('exit_code', 'n/a')})")
            tail = str(step.get("stderr_tail", "")).strip()
            if tail:
                notes.append(f"`{name}` stderr tail:\n```\n{tail[-400:]}\n```")
    return actionable, notes


def render_issue_body(summary: dict, actionable: list[str], notes: list[str]) -> str:
    failed = summary.get("failed_steps", [])
    lines = [
        "# Autonomous NOC Self-Improvement",
        "",
        "Detected by `autonomous_noc.py` after control-loop execution.",
        "",
        "## Objective",
        "",
        "Fix systemic orchestration failures/degradations to improve long-run autonomous throughput.",
        "",
        "## Trigger",
        "",
        f"- Timestamp: `{summary.get('timestamp_utc', '')}`",
        f"- Status: `{summary.get('status', '')}`",
        f"- Failed steps: `{', '.join(failed) if failed else 'none'}`",
        "",
        "## Actionable Findings",
        "",
    ]
    for item in actionable:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Scope permitido",
            "",
            "- `scripts/orchestrator/**`",
            "- `.github/workflows/**`",
            "- `docs/**`",
            "",
            "## NO tocar",
            "",
            "- `policies/path_locks.yml` (unless governance requires it)",
            "",
            "## Acceptance Criteria",
            "",
            "- [ ] Root cause identified for each failing step.",
            "- [ ] Reproduction test added or updated.",
            "- [ ] `make verify` passes after fix.",
            "",
            "## Test command",
            "",
            "- `make verify`",
            "",
            "## Definition of Done",
            "",
            "- [ ] No failing step in next autonomous NOC run for this failure signature.",
            "- [ ] Change merged following standard review/merge policy.",
            "",
        ]
    )
    if notes:
        lines.extend(["## Notes", ""])
        lines.extend(f"- {item}" for item in notes[:10])
        lines.append("")
    return "\n".join(lines)


def title_from_signature(actionable: list[str]) -> str:
    key = "|".join(sorted(actionable)) or "no-failures"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    day = utc_now().strftime("%Y-%m-%d")
    return f"[System:improvement][R:med] Autonomous NOC self-heal {day} ({digest})"


def detect_token_from_gh_auth() -> str:
    result = subprocess.run(
        ["gh", "auth", "token"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def detect_repo_from_git() -> str:
    result = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    remote = (result.stdout or "").strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", remote)
    return match.group(1) if match else ""


def create_issue(repo: str, title: str, body: str, dry_run: bool) -> int:
    if dry_run:
        return 0
    cmd = [
        "gh",
        "issue",
        "create",
        "--repo",
        repo,
        "--title",
        title,
        "--body",
        body,
        "--label",
        "System:improvement",
        "--label",
        "System:metrics",
        "--label",
        "V:infra",
        "--label",
        "R:med",
        "--label",
        "S:ready-for-agent",
    ]
    result = run(cmd, capture=True)
    out = (result.stdout or "").strip()
    if out.rsplit("/", 1)[-1].isdigit():
        return int(out.rsplit("/", 1)[-1])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Open System:improvement issue from autonomous NOC summary when failures are detected.")
    parser.add_argument("--summary", required=True)
    parser.add_argument("--repo", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    summary = load_json(Path(args.summary), {})
    if not isinstance(summary, dict):
        print("[auto-improvement] invalid summary payload")
        return 1

    actionable, notes = summarize_failures(summary)
    if not actionable:
        print("[auto-improvement] no actionable failures detected")
        return 0

    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip() or detect_token_from_gh_auth()
    if token:
        os.environ.setdefault("GH_TOKEN", token)
        os.environ.setdefault("GITHUB_TOKEN", token)

    if not token and not args.dry_run:
        print("[auto-improvement] missing GITHUB_TOKEN/GH_TOKEN; cannot create issue")
        return 0

    repo = args.repo or os.environ.get("GITHUB_REPOSITORY") or detect_repo_from_git() or detect_repo()
    title = title_from_signature(actionable)
    open_issues = list_open_issues(repo, limit=300)
    existing = next((item for item in open_issues if str(item.get("title", "")).strip() == title), None)
    if existing:
        print(
            json.dumps(
                {
                    "status": "duplicate-open",
                    "repo": repo,
                    "issue_number": existing.get("number"),
                    "title": title,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    body = render_issue_body(summary, actionable, notes)
    issue_number = create_issue(repo, title, body, dry_run=args.dry_run)
    payload = {
        "status": "created" if not args.dry_run else "dry-run",
        "repo": repo,
        "issue_number": issue_number,
        "title": title,
        "actionable_count": len(actionable),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
