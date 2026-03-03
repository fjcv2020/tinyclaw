#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

from policy_runtime import load_worker_policy, runtime_route
from state_machine import current_state, transition_labels
from telemetry import emit_metric_event
from validate_task_card import validate_body

COPILOT_ASSIGNEE = "copilot-swe-agent[bot]"


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=check, capture_output=capture, text=True)


def gh_json(*args: str) -> dict:
    result = run(["gh", *args], capture=True)
    return json.loads(result.stdout)


def gh_text(*args: str) -> str:
    result = run(["gh", *args], capture=True)
    return result.stdout.strip()


def detect_repo() -> str:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    remote = run(["git", "remote", "get-url", "origin"], capture=True).stdout.strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", remote)
    if match:
        return match.group(1)
    raise RuntimeError("Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo")


def labels_to_names(issue: dict) -> list[str]:
    return [label.get("name", "") for label in issue.get("labels", [])]


def pick_label(labels: list[str], prefix: str, default: str) -> str:
    for label in labels:
        if label.startswith(prefix):
            return label
    return default


def transition_issue(repo: str, issue_number: int, labels: list[str], target: str) -> tuple[bool, list[str], str]:
    ok, transitioned, reason = transition_labels(labels, target)
    if not ok:
        return False, labels, reason
    source = current_state(labels)
    if source and source != target:
        run(
            [
                "gh",
                "issue",
                "edit",
                str(issue_number),
                "--repo",
                repo,
                "--remove-label",
                source,
            ],
            check=False,
        )
    if target not in labels:
        run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--add-label", target], check=False)
    return True, transitioned, "ok"


def assign_with_agent_payload(repo: str, issue_number: int, model: str, instructions: str) -> None:
    payload = {
        "assignees": [COPILOT_ASSIGNEE],
        "agent_assignment": {
            "target_repo": repo,
            "base_branch": "main",
            "custom_instructions": instructions,
            "custom_agent": "",
            "model": model or "",
        },
    }
    subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "POST",
            "-H",
            "Accept: application/vnd.github+json",
            "-H",
            "X-GitHub-Api-Version: 2022-11-28",
            f"/repos/{repo}/issues/{issue_number}/assignees",
            "--input",
            "-",
        ],
        input=json.dumps(payload),
        text=True,
        check=True,
        capture_output=True,
    )


def assign_fallback(repo: str, issue_number: int) -> None:
    run(
        [
            "gh",
            "issue",
            "edit",
            str(issue_number),
            "--repo",
            repo,
            "--add-assignee",
            COPILOT_ASSIGNEE,
        ],
        check=True,
        capture=False,
    )


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: assign_copilot.py <issue_number>")
        return 2

    enabled = os.environ.get("COPILOT_ASSIGN_ENABLED", "true").lower()
    if enabled not in ("1", "true", "yes"):
        print("copilot assignment disabled by env")
        return 0

    issue_number = int(sys.argv[1])
    repo = detect_repo()
    issue = gh_json(
        "issue",
        "view",
        str(issue_number),
        "--repo",
        repo,
        "--json",
        "number,title,body,labels,assignees",
    )
    labels = labels_to_names(issue)
    risk = pick_label(labels, "R:", "R:low")
    vertical = pick_label(labels, "V:", "V:infra")
    state = current_state(labels)

    if risk != "R:low":
        print(f"skip issue #{issue_number}: risk={risk} (only R:low for copilot auto dispatch)")
        return 0
    if state not in ("S:ready-for-agent", "S:queued"):
        print(f"skip issue #{issue_number}: state={state}")
        return 0

    missing = validate_body(issue.get("body", ""))
    if missing:
        run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--remove-label", "S:ready-for-agent"], check=False)
        run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--add-label", "S:needs-task-card"], check=False)
        run(
            [
                "gh",
                "issue",
                "comment",
                str(issue_number),
                "--repo",
                repo,
                "--body",
                "Task Card incompleta para dispatch a Copilot:\n" + "\n".join(f"- {m}" for m in missing),
            ],
            check=False,
        )
        return 1

    policy = load_worker_policy()
    route = runtime_route(policy, vertical)
    model = os.environ.get("COPILOT_MODEL_OVERRIDE", route.get("model", ""))
    instructions = (
        "Follow Task Card strictly. Respect Scope permitido and NO tocar. "
        "Run verify before final PR update. Keep changes minimal and deterministic."
    )

    try:
        assign_with_agent_payload(repo, issue_number, model, instructions)
    except Exception as error:
        print(f"copilot assignment payload failed for #{issue_number}: {error}; trying fallback")
        try:
            assign_fallback(repo, issue_number)
        except Exception as fallback_error:
            print(f"copilot fallback assignment failed for #{issue_number}: {fallback_error}")
            return 1

    moved, reason = transition_issue(repo, issue_number, labels, "S:queued")
    if not moved:
        print(f"state transition rejected for #{issue_number}: {reason}")
        return 1

    run(
        [
            "gh",
            "issue",
            "comment",
            str(issue_number),
            "--repo",
            repo,
            "--body",
            f"Copilot coding agent assigned (`{COPILOT_ASSIGNEE}`) for `{vertical}` `{risk}`. model hint: `{model or 'default'}`.",
        ],
        check=False,
    )

    emit_metric_event(
        {
            "event": "copilot_assigned",
            "issue": issue_number,
            "pr": None,
            "state_from": state,
            "state_to": "S:queued",
            "vertical": vertical,
            "risk": risk,
            "duration_sec": 0,
            "cost_estimate": 0,
            "worker": COPILOT_ASSIGNEE,
        }
    )
    print(f"copilot assigned issue #{issue_number}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
