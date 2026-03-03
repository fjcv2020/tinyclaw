#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
import urllib.request
from urllib.error import HTTPError
from pathlib import Path

from state_machine import transition_labels
from telemetry import append_decision_log, emit_metric_event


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


def parse_merge_rules(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    risk_rules: dict[str, dict] = {}
    current = None
    for line in text.splitlines():
        risk = re.match(r"^\s{2}(R:(?:low|med|high)):\s*$", line)
        if risk:
            current = risk.group(1)
            risk_rules[current] = {}
            continue

        if not current:
            continue

        kv = re.match(r"^\s{4}([a-z_]+):\s*(.+?)\s*$", line)
        if not kv:
            continue
        key = kv.group(1)
        raw = kv.group(2)
        if raw in ("true", "false"):
            value = raw == "true"
        elif re.match(r"^\d+$", raw):
            value = int(raw)
        else:
            value = raw.strip('"')
        risk_rules[current][key] = value

    return risk_rules


def infer_pr_number(event_path: str) -> int | None:
    try:
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except Exception:
        return None

    pull_request = payload.get("pull_request")
    if pull_request and pull_request.get("number"):
        return int(pull_request["number"])

    check_suite = payload.get("check_suite")
    if check_suite:
        prs = check_suite.get("pull_requests", [])
        if prs and prs[0].get("number"):
            return int(prs[0]["number"])

    return None


def pick_risk(labels: list[dict]) -> str:
    for label in labels:
        name = label.get("name", "")
        if name.startswith("R:"):
            return name
    return "R:med"


def verify_check_state(repo: str, sha: str, token: str) -> tuple[bool, bool]:
    try:
        checks = gh_request("GET", repo, f"/commits/{sha}/check-runs", token)
    except HTTPError as error:
        if error.code in (403, 404):
            return False, False
        raise
    runs = checks.get("check_runs", [])
    verify_running = False
    for run in runs:
        name = run.get("name", "").lower()
        status = run.get("status", "")
        conclusion = run.get("conclusion", "")
        if "verify" not in name:
            continue
        if status != "completed":
            verify_running = True
        if conclusion == "success":
            return True, False
    return False, verify_running


def reviewer_exec_check_state(repo: str, sha: str, token: str) -> tuple[bool, bool]:
    try:
        checks = gh_request("GET", repo, f"/commits/{sha}/check-runs", token)
    except HTTPError as error:
        if error.code in (403, 404):
            return False, False
        raise

    runs = checks.get("check_runs", [])
    reviewer_runs = [run for run in runs if run.get("name", "").startswith("reviewer-exec/")]

    if not reviewer_runs:
        return False, True

    running = any(run.get("status", "") != "completed" for run in reviewer_runs)
    failure_conclusions = {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale"}
    has_failure = any(run.get("conclusion", "") in failure_conclusions for run in reviewer_runs)
    if has_failure:
        return False, False

    has_success = any(run.get("conclusion", "") == "success" for run in reviewer_runs)
    if has_success and not running:
        return True, False

    return False, running


def wait_for_verify_pass(repo: str, sha: str, token: str, timeout_seconds: int = 120, interval_seconds: int = 6) -> bool:
    deadline = time.time() + timeout_seconds
    while True:
        passed, running = verify_check_state(repo, sha, token)
        if passed:
            return True
        if time.time() >= deadline or not running:
            return False
        time.sleep(interval_seconds)


def wait_for_reviewer_exec_pass(repo: str, sha: str, token: str, timeout_seconds: int = 180, interval_seconds: int = 6) -> bool:
    deadline = time.time() + timeout_seconds
    while True:
        passed, running = reviewer_exec_check_state(repo, sha, token)
        if passed:
            return True
        if time.time() >= deadline or not running:
            return False
        time.sleep(interval_seconds)


def count_approvals(repo: str, pr_number: int, token: str) -> tuple[int, int]:
    reviews = gh_request("GET", repo, f"/pulls/{pr_number}/reviews", token)
    approved_by_user: dict[str, tuple[bool, bool]] = {}
    for review in reviews:
        user = review.get("user", {}).get("login", "")
        state = review.get("state", "")
        if not user:
            continue
        is_human = not user.endswith("[bot]")
        approved_by_user[user] = (state == "APPROVED", is_human)

    total = sum(1 for approved, _ in approved_by_user.values() if approved)
    human = sum(1 for approved, is_human in approved_by_user.values() if approved and is_human)
    return total, human


def has_agent_signal(labels: list[dict]) -> bool:
    names = [label.get("name", "") for label in labels]
    return "S:in-review" in names or "S:verify-pass" in names


def infer_issue_from_pr_body(body: str) -> int | None:
    matches = re.findall(r"(?:Closes|Close|Fixes|Fix)\s+#(\d+)", body or "", flags=re.IGNORECASE)
    if not matches:
        return None
    return int(matches[-1])


def update_issue_state(repo: str, issue_number: int, token: str, target: str) -> None:
    issue = gh_request("GET", repo, f"/issues/{issue_number}", token)
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    ok, transitioned, _ = transition_labels(labels, target)
    if ok:
        labels = transitioned
    elif target not in labels:
        labels.append(target)
    gh_request("PATCH", repo, f"/issues/{issue_number}", token, payload={"labels": labels})


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not token or not repo:
        print("missing required env: GITHUB_TOKEN and GITHUB_REPOSITORY")
        return 1

    rules_path = Path("policies/merge_rules.yml")
    if not rules_path.exists():
        print("merge rules file missing")
        return 1

    pr_number = int(sys.argv[1]) if len(sys.argv) > 1 else infer_pr_number(event_path)
    if not pr_number:
        print("no pull request detected in event context; skipping")
        return 0

    rules = parse_merge_rules(rules_path)
    pr = gh_request("GET", repo, f"/pulls/{pr_number}", token)
    if pr.get("state") != "open" or pr.get("draft"):
        print("pr not open/ready; skipping")
        return 0

    labels = pr.get("labels", [])
    risk = pick_risk(labels)
    risk_cfg = rules.get(risk, rules.get("R:med", {}))
    sha = pr.get("head", {}).get("sha", "")
    linked_issue = infer_issue_from_pr_body(pr.get("body", ""))
    started_at = pr.get("created_at")

    verify_ok = True
    if risk_cfg.get("require_verify_pass", False):
        verify_ok = wait_for_verify_pass(repo, sha, token)

    reviewer_exec_ok = True
    if risk_cfg.get("require_reviewer_exec_pass", False):
        reviewer_exec_ok = wait_for_reviewer_exec_pass(repo, sha, token)

    agent_ok = True
    if risk_cfg.get("require_agent_review", False):
        agent_ok = has_agent_signal(labels)

    total_approvals, human_approvals = count_approvals(repo, pr_number, token)
    min_approvals = int(risk_cfg.get("min_approvals", 0))
    approvals_ok = total_approvals >= min_approvals
    human_required_ok = True
    if risk_cfg.get("require_human_approval", False):
        human_required_ok = human_approvals >= 1

    if not (verify_ok and reviewer_exec_ok and agent_ok and approvals_ok and human_required_ok):
        emit_metric_event({
            "event": "merge_policy_wait",
            "issue": linked_issue,
            "pr": pr_number,
            "state_from": "S:in-review",
            "state_to": "S:in-review",
            "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
            "risk": risk,
            "duration_sec": 0,
            "cost_estimate": 0,
        })
        print(json.dumps({
            "pr": pr_number,
            "risk": risk,
            "verify_ok": verify_ok,
            "reviewer_exec_ok": reviewer_exec_ok,
            "agent_ok": agent_ok,
            "approvals_ok": approvals_ok,
            "human_required_ok": human_required_ok,
            "total_approvals": total_approvals,
            "human_approvals": human_approvals,
            "required_approvals": min_approvals,
            "action": "wait",
        }))
        return 0

    if risk_cfg.get("allow_auto_merge", False):
        merged = gh_request(
            "PUT",
            repo,
            f"/pulls/{pr_number}/merge",
            token,
            payload={"merge_method": "squash"},
        )
        if linked_issue:
            update_issue_state(repo, linked_issue, token, "S:merged")
        cycle_time = 0
        if started_at:
            try:
                created = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                cycle_time = int((datetime.now(timezone.utc) - created).total_seconds())
            except Exception:
                cycle_time = 0
        decision_entry = {
            "issue": linked_issue if linked_issue else "n/a",
            "pr": pr_number,
            "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
            "risk": risk,
            "worker": "auto",
            "verify_attempts": "n/a",
            "review_rounds": len(gh_request("GET", repo, f"/pulls/{pr_number}/reviews", token)),
            "cycle_time_sec": cycle_time,
            "cost_estimate": 0,
            "merge_trigger": "auto-merge-policy",
            "outcome": "merged",
        }
        append_decision_log(decision_entry)
        emit_metric_event({
            "event": "auto_merged",
            "issue": linked_issue,
            "pr": pr_number,
            "state_from": "S:verify-pass",
            "state_to": "S:merged",
            "vertical": decision_entry["vertical"],
            "risk": risk,
            "duration_sec": cycle_time,
            "cost_estimate": 0,
        })
        print(json.dumps({
            "pr": pr_number,
            "risk": risk,
            "action": "merged",
            "result": merged,
        }))
        return 0

    print(json.dumps({
        "pr": pr_number,
        "risk": risk,
        "action": "manual-merge-required",
    }))
    append_decision_log({
        "issue": linked_issue if linked_issue else "n/a",
        "pr": pr_number,
        "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
        "risk": risk,
        "worker": "n/a",
        "verify_attempts": "n/a",
        "review_rounds": len(gh_request("GET", repo, f"/pulls/{pr_number}/reviews", token)),
        "cycle_time_sec": 0,
        "cost_estimate": 0,
        "merge_trigger": "manual-required",
        "outcome": "pending-manual-merge",
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
