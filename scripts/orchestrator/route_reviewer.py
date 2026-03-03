#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from urllib.error import HTTPError
from pathlib import Path

from state_machine import transition_labels
from telemetry import emit_metric_event


def gh_request(method: str, repo: str, path: str, token: str, payload: dict | None = None) -> dict:
    url = f"https://api.github.com/repos/{repo}{path}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, method=method, data=data)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    with urllib.request.urlopen(req) as response:
        raw = response.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def try_approve_low_risk(repo: str, pr_number: int, token: str) -> tuple[bool, str]:
    try:
        gh_request(
            "POST",
            repo,
            f"/pulls/{pr_number}/reviews",
            token,
            payload={
                "event": "APPROVE",
                "body": "Automated reviewer approval for R:low after routing checks.",
            },
        )
        return True, "approved"
    except HTTPError as error:
        if error.code == 422:
            return False, "approval-skipped-422"
        raise


def parse_reviewer_matrix(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    reviewers: dict[str, dict] = {}
    in_reviewers = False
    current_vertical = None
    for line in text.splitlines():
        if line.strip() == "reviewers:":
            in_reviewers = True
            continue
        if not in_reviewers:
            continue
        if re.match(r"^risk_thresholds:\s*$", line):
            break

        v_match = re.match(r"^\s{2}(V:[a-z]+):\s*$", line)
        if v_match:
            current_vertical = v_match.group(1)
            reviewers[current_vertical] = {}
            continue

        if not current_vertical:
            continue

        kv = re.match(r"^\s{4}(agent|model|instructions):\s*(.+?)\s*$", line)
        if kv:
            key = kv.group(1)
            value = kv.group(2).strip().strip('"')
            reviewers[current_vertical][key] = value
            continue

        tools = re.match(r"^\s{4}tools:\s*\[(.*)\]\s*$", line)
        if tools:
            values = [v.strip().strip('"') for v in tools.group(1).split(",") if v.strip()]
            reviewers[current_vertical]["tools"] = values

    return reviewers


def find_label(labels: list[dict], prefix: str, default: str) -> str:
    for label in labels:
        name = label.get("name", "")
        if name.startswith(prefix):
            return name
    return default


def add_label_if_missing(repo: str, issue_number: int, labels: list[str], token: str, label: str) -> None:
    if label in labels:
        return
    ok, transitioned, _ = transition_labels(labels, label)
    updated = transitioned if ok else labels + [label]
    gh_request("PATCH", repo, f"/issues/{issue_number}", token, payload={"labels": updated})
    emit_metric_event({
        "event": "reviewer_routed",
        "issue": None,
        "pr": issue_number,
        "state_from": next((x for x in labels if x.startswith("S:")), None),
        "state_to": label,
        "vertical": next((x for x in labels if x.startswith("V:")), "V:infra"),
        "risk": next((x for x in labels if x.startswith("R:")), "R:med"),
        "duration_sec": 0,
        "cost_estimate": 0,
    })


def bot_already_approved(reviews: list[dict], head_sha: str) -> bool:
    for review in reviews:
        user = review.get("user", {}).get("login", "")
        state = review.get("state", "")
        commit_id = review.get("commit_id", "")
        if user == "github-actions[bot]" and state == "APPROVED" and commit_id == head_sha:
            return True
    return False


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: route_reviewer.py <pr-number>")
        return 2

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("missing required env: GITHUB_TOKEN and GITHUB_REPOSITORY")
        return 1

    matrix_path = Path("policies/reviewer_matrix.yml")
    if not matrix_path.exists():
        print("reviewer matrix missing")
        return 1

    pr_number = int(sys.argv[1])
    reviewers = parse_reviewer_matrix(matrix_path)

    pr = gh_request("GET", repo, f"/pulls/{pr_number}", token)
    labels = pr.get("labels", [])
    label_names = [label.get("name", "") for label in labels]
    vertical = find_label(labels, "V:", "V:infra")
    risk = find_label(labels, "R:", "R:med")
    head_sha = pr.get("head", {}).get("sha", "")

    policy = reviewers.get(vertical, {
        "agent": "github-copilot-pr-reviewer",
        "model": "gemini-3.1-pro-preview",
        "tools": ["general"],
        "instructions": "focus on correctness, risk, and contract compliance",
    })

    comment = (
        "## Reviewer Dispatch\n\n"
        f"- Vertical: `{vertical}`\n"
        f"- Risk: `{risk}`\n"
        f"- Reviewer Agent: `{policy.get('agent', 'n/a')}`\n"
        f"- Reviewer Model: `{policy.get('model', 'n/a')}`\n"
        f"- Suggested Tools: `{', '.join(policy.get('tools', []))}`\n"
        f"- Focus: {policy.get('instructions', 'n/a')}\n\n"
        "_Automated routing by `reviewer-dispatch` workflow._"
    )

    gh_request("POST", repo, f"/issues/{pr_number}/comments", token, payload={"body": comment})
    add_label_if_missing(repo, pr_number, label_names, token, "S:in-review")

    if risk == "R:low" and not pr.get("draft", False):
        reviews = gh_request("GET", repo, f"/pulls/{pr_number}/reviews", token)
        if not bot_already_approved(reviews, head_sha):
            try:
                ok, reason = try_approve_low_risk(repo, pr_number, token)
                if not ok:
                    print(json.dumps({
                        "pr": pr_number,
                        "risk": risk,
                        "status": reason,
                    }))
            except Exception as error:
                print(json.dumps({
                    "pr": pr_number,
                    "risk": risk,
                    "status": "approval-skipped",
                    "detail": str(error),
                }))

    print(json.dumps({
        "pr": pr_number,
        "vertical": vertical,
        "risk": risk,
        "status": "routed",
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
