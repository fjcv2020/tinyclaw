#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from urllib.error import HTTPError

from state_machine import transition_labels
from telemetry import emit_metric_event


REPO_FALLBACK = ""
MARKER = "<!-- metaos-ci-fixer-round:"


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


def gh_request(method: str, repo: str, path: str, token: str, payload: dict | None = None) -> dict:
    url = f"https://api.github.com/repos/{repo}{path}"
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, method=method, data=body)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    with urllib.request.urlopen(req) as response:
        raw = response.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def infer_pr_from_event(event_path: str) -> int | None:
    if not event_path:
        return None
    try:
        payload = json.loads(open(event_path, "r", encoding="utf-8").read())
    except Exception:
        return None

    workflow_run = payload.get("workflow_run", {})
    prs = workflow_run.get("pull_requests", [])
    if prs:
        number = prs[0].get("number")
        return int(number) if number else None
    return None


def pick_risk(labels: list[dict]) -> str:
    for label in labels:
        name = label.get("name", "")
        if name.startswith("R:"):
            return name
    return "R:med"


def infer_issue_from_pr_body(body: str) -> int | None:
    matches = re.findall(r"(?:Closes|Close|Fixes|Fix)\s+#(\d+)", body or "", flags=re.IGNORECASE)
    if not matches:
        return None
    return int(matches[-1])


def failed_checks(repo: str, sha: str, token: str) -> list[dict]:
    data = gh_request("GET", repo, f"/commits/{sha}/check-runs", token)
    runs = data.get("check_runs", [])
    failures = []
    for run in runs:
        conclusion = run.get("conclusion")
        if conclusion in {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale"}:
            failures.append(
                {
                    "name": run.get("name", "unknown"),
                    "conclusion": conclusion,
                    "url": run.get("html_url", ""),
                }
            )
    return failures


def count_rounds(repo: str, pr_number: int, token: str) -> int:
    comments = gh_request("GET", repo, f"/issues/{pr_number}/comments", token)
    if not isinstance(comments, list):
        return 0
    rounds = 0
    for comment in comments:
        body = str(comment.get("body", ""))
        match = re.search(r"metaos-ci-fixer-round:(\\d+)", body)
        if not match:
            continue
        rounds = max(rounds, int(match.group(1)))
    return rounds


def set_issue_blocked(repo: str, issue_number: int, token: str, reason: str) -> None:
    issue = gh_request("GET", repo, f"/issues/{issue_number}", token)
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    ok, transitioned, _ = transition_labels(labels, "S:blocked")
    target_labels = transitioned if ok else labels
    if "S:blocked" not in target_labels:
        target_labels.append("S:blocked")
    gh_request("PATCH", repo, f"/issues/{issue_number}", token, payload={"labels": target_labels})
    gh_request(
        "POST",
        repo,
        f"/issues/{issue_number}/comments",
        token,
        payload={"body": f"Supervisor CI fixer escalated to `S:blocked`: {reason}"},
    )


def maybe_requeue_issue(repo: str, issue_number: int, token: str) -> bool:
    issue = gh_request("GET", repo, f"/issues/{issue_number}", token)
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    ok, transitioned, _ = transition_labels(labels, "S:queued")
    if not ok:
        return False
    gh_request("PATCH", repo, f"/issues/{issue_number}", token, payload={"labels": transitioned})
    return True


def main() -> int:
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip() or detect_token_from_gh_auth()
    repo = (os.environ.get("GITHUB_REPOSITORY", REPO_FALLBACK) or "").strip() or detect_repo_from_git()
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    max_rounds = int(os.environ.get("CI_FIXER_MAX_ROUNDS", "2"))
    if not token or not repo:
        print("missing required env: GITHUB_TOKEN and GITHUB_REPOSITORY")
        return 1

    pr_number = int(sys.argv[1]) if len(sys.argv) > 1 else infer_pr_from_event(event_path)
    if not pr_number:
        print("no PR attached to workflow_run; skipping")
        return 0

    pr = gh_request("GET", repo, f"/pulls/{pr_number}", token)
    labels = pr.get("labels", [])
    risk = pick_risk(labels)
    if risk != "R:low":
        print(f"skip ci_fixer for PR #{pr_number}: risk={risk}")
        return 0

    sha = pr.get("head", {}).get("sha", "")
    if not sha:
        print("missing PR head sha")
        return 1

    failures = failed_checks(repo, sha, token)
    if not failures:
        print(f"no failed checks for PR #{pr_number}")
        return 0

    linked_issue = infer_issue_from_pr_body(pr.get("body", ""))
    rounds = count_rounds(repo, pr_number, token)
    next_round = rounds + 1

    if rounds >= max_rounds:
        lines = [
            f"{MARKER}{next_round} -->",
            "MetaOS CI Fixer alcanzó el límite de rondas automáticas.",
            "",
            "Checks fallidos detectados:",
        ]
        for item in failures[:8]:
            link = item["url"] if item["url"] else "(sin URL)"
            lines.append(f"- `{item['name']}` -> `{item['conclusion']}` {link}")
        lines.extend(["", f"Escalado manual tras {rounds} ronda(s)."])
        gh_request("POST", repo, f"/issues/{pr_number}/comments", token, payload={"body": "\n".join(lines)})
        if linked_issue:
            set_issue_blocked(repo, linked_issue, token, "max CI fixer rounds reached")
        emit_metric_event(
            {
                "event": "ci_fixer_escalated",
                "issue": linked_issue,
                "pr": pr_number,
                "state_from": "S:in-review",
                "state_to": "S:blocked",
                "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
                "risk": risk,
                "duration_sec": 0,
                "cost_estimate": 0,
                "failed_checks": len(failures),
                "round": next_round,
            }
        )
        print(json.dumps({"pr": pr_number, "action": "escalated", "round": next_round}))
        return 0

    lines = [
        f"{MARKER}{next_round} -->",
        f"MetaOS CI Fixer detectó checks fallidos (ronda {next_round}/{max_rounds}):",
        "",
    ]
    for item in failures[:8]:
        link = item["url"] if item["url"] else "(sin URL)"
        lines.append(f"- `{item['name']}` -> `{item['conclusion']}` {link}")

    auto_requeue = os.environ.get("CI_FIXER_AUTO_REQUEUE", "false").lower() in {"1", "true", "yes"}
    requeued = False
    if auto_requeue and linked_issue:
        try:
            requeued = maybe_requeue_issue(repo, linked_issue, token)
        except HTTPError:
            requeued = False

    if requeued:
        lines.extend(
            [
                "",
                f"Issue vinculada `#{linked_issue}` reencolada a `S:queued` para nuevo intento automático.",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "Acción recomendada: revisar logs de checks y volver a poner la issue en `S:ready-for-agent` si procede.",
            ]
        )

    gh_request("POST", repo, f"/issues/{pr_number}/comments", token, payload={"body": "\n".join(lines)})

    emit_metric_event(
        {
            "event": "ci_fixer_detected",
            "issue": linked_issue,
            "pr": pr_number,
            "state_from": "S:in-review",
            "state_to": "S:in-review",
            "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
            "risk": risk,
            "duration_sec": 0,
            "cost_estimate": 0,
            "failed_checks": len(failures),
            "auto_requeue": requeued,
            "round": next_round,
        }
    )

    print(json.dumps({"pr": pr_number, "failed_checks": len(failures), "auto_requeue": requeued, "round": next_round}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
