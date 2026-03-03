#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
import urllib.request

from state_machine import current_state, transition_labels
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


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def infer_pr_number(event_path: str) -> int | None:
    if not event_path:
        return None
    payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    pull_request = payload.get("pull_request")
    if pull_request and pull_request.get("number"):
        return int(pull_request["number"])
    check_suite = payload.get("check_suite", {})
    pull_requests = check_suite.get("pull_requests", [])
    if pull_requests and pull_requests[0].get("number"):
        return int(pull_requests[0]["number"])
    return None


def find_label(labels: list[dict], prefix: str, default: str) -> str:
    for label in labels:
        name = label.get("name", "")
        if name.startswith(prefix):
            return name
    return default


def load_matrix(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_profile(matrix: dict) -> tuple[str, dict]:
    defaults = matrix.get("defaults", {})
    profiles = matrix.get("profiles", {})
    requested = (os.environ.get("REVIEWER_EXEC_PROFILE", "") or "").strip()
    selected = requested or str(defaults.get("profile", "project-template"))
    profile = profiles.get(selected, {})
    if not profile and selected != "project-template":
        selected = "project-template"
        profile = profiles.get(selected, {})
    return selected, profile


def paths_available(check: dict) -> bool:
    any_paths = check.get("if_paths_any", [])
    all_paths = check.get("if_paths_all", [])
    if any_paths and not any(Path(p).exists() for p in any_paths):
        return False
    if all_paths and not all(Path(p).exists() for p in all_paths):
        return False
    return True


def run_command(command: str, timeout_seconds: int) -> tuple[int, str, str, bool]:
    try:
        result = subprocess.run(
            command,
            shell=True,
            text=True,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
        return result.returncode, result.stdout or "", result.stderr or "", False
    except subprocess.TimeoutExpired as timeout:
        out = timeout.stdout or ""
        err = timeout.stderr or ""
        return 124, str(out), str(err), True


def truncate_text(text: str, limit: int = 60000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n\n...[truncated]"


def create_check_run(repo: str, token: str, name: str, sha: str, details_url: str | None = None) -> int:
    payload = {
        "name": name,
        "head_sha": sha,
        "status": "in_progress",
        "started_at": iso_now(),
        "output": {
            "title": name,
            "summary": "Execution started",
        },
    }
    if details_url:
        payload["details_url"] = details_url
    created = gh_request("POST", repo, "/check-runs", token, payload)
    return int(created["id"])


def complete_check_run(
    repo: str,
    token: str,
    check_run_id: int,
    conclusion: str,
    summary: str,
    text: str,
) -> None:
    gh_request(
        "PATCH",
        repo,
        f"/check-runs/{check_run_id}",
        token,
        payload={
            "status": "completed",
            "conclusion": conclusion,
            "completed_at": iso_now(),
            "output": {
                "title": "reviewer-exec",
                "summary": summary,
                "text": truncate_text(text),
            },
        },
    )


def update_pr_label(repo: str, pr_number: int, token: str, add: str | None = None, remove: str | None = None) -> None:
    issue = gh_request("GET", repo, f"/issues/{pr_number}", token)
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    source = current_state(labels)
    if add:
        ok, transitioned, _ = transition_labels(labels, add)
        if ok:
            labels = transitioned
        elif add not in labels:
            labels.append(add)
    if remove and remove in labels:
        labels = [name for name in labels if name != remove]

    gh_request("PATCH", repo, f"/issues/{pr_number}", token, payload={"labels": labels})
    if add:
        emit_metric_event(
            {
                "event": "reviewer_exec_state",
                "issue": None,
                "pr": pr_number,
                "state_from": source,
                "state_to": add,
                "vertical": find_label(issue.get("labels", []), "V:", "V:infra"),
                "risk": find_label(issue.get("labels", []), "R:", "R:med"),
                "duration_sec": 0,
                "cost_estimate": 0,
            }
        )


def resolve_vertical_checks(matrix: dict, profile: dict, vertical: str) -> list[dict]:
    base = matrix.get("verticals", {}).get(vertical, {}).get("checks", [])
    profile_vertical = profile.get("verticals", {}).get(vertical, {}) if isinstance(profile, dict) else {}
    if isinstance(profile_vertical, dict) and "checks" in profile_vertical:
        return profile_vertical.get("checks", [])
    return base


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    details_url = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_id = os.environ.get("GITHUB_RUN_ID", "")

    if not token or not repo:
        print("missing required env: GITHUB_TOKEN and GITHUB_REPOSITORY")
        return 1

    pr_number = int(sys.argv[1]) if len(sys.argv) > 1 else infer_pr_number(event_path)
    if not pr_number:
        print("no pull request detected in event context; skipping")
        return 0

    matrix_path = Path("policies/reviewer_exec_matrix.json")
    if not matrix_path.exists():
        print("reviewer exec matrix missing")
        return 1

    matrix = load_matrix(matrix_path)
    defaults = matrix.get("defaults", {})
    profile_name, profile = resolve_profile(matrix)
    settings = profile.get("settings", {}) if isinstance(profile, dict) else {}
    default_timeout = int(settings.get("timeout_seconds", defaults.get("timeout_seconds", 900)))
    missing_path_behavior = str(settings.get("missing_path_behavior", "skip-neutral"))
    require_executed_check = bool(settings.get("require_executed_check", True))

    pr = gh_request("GET", repo, f"/pulls/{pr_number}", token)
    labels = pr.get("labels", [])
    vertical = find_label(labels, "V:", "V:infra")
    risk = find_label(labels, "R:", "R:med")
    head_sha = pr.get("head", {}).get("sha", "")

    details_link = f"{details_url}/{repo}/actions/runs/{run_id}" if run_id else None
    configured = resolve_vertical_checks(matrix, profile, vertical)

    required_failures = 0
    executed_success = 0
    executed_total = 0

    if not configured:
        check_id = create_check_run(repo, token, "reviewer-exec/noop", head_sha, details_link)
        complete_check_run(
            repo,
            token,
            check_id,
            "neutral",
            f"No reviewer checks configured for {vertical}",
            "Configure policies/reviewer_exec_matrix.json to enable executable reviewer checks.",
        )
        print(json.dumps({
            "pr": pr_number,
            "vertical": vertical,
            "risk": risk,
            "profile": profile_name,
            "status": "noop",
        }))
        return 0

    for check in configured:
        check_name = f"reviewer-exec/{check['id']}"
        required = bool(check.get("required", True))
        timeout_seconds = int(check.get("timeout_seconds", default_timeout))
        command = str(check.get("command", "")).strip()

        check_run_id = create_check_run(repo, token, check_name, head_sha, details_link)

        if not command:
            summary = "Missing command in reviewer_exec_matrix"
            complete_check_run(repo, token, check_run_id, "failure", summary, summary)
            if required:
                required_failures += 1
            executed_total += 1
            continue

        if not paths_available(check):
            if required and missing_path_behavior == "fail-required":
                executed_total += 1
                required_failures += 1
                complete_check_run(
                    repo,
                    token,
                    check_run_id,
                    "failure",
                    "Required check blocked by path guard",
                    "Configured guard paths were not found in this repository and profile requires failure.",
                )
            else:
                complete_check_run(
                    repo,
                    token,
                    check_run_id,
                    "neutral",
                    "Skipped by path guard",
                    "Configured guard paths were not found in this repository. Check skipped.",
                )
            continue

        return_code, stdout, stderr, timed_out = run_command(command, timeout_seconds)
        executed_total += 1

        if return_code == 0:
            executed_success += 1
            complete_check_run(
                repo,
                token,
                check_run_id,
                "success",
                f"PASS: {check_name}",
                f"$ {command}\n\nSTDOUT:\n{stdout}\n\nSTDERR:\n{stderr}",
            )
            continue

        conclusion = "timed_out" if timed_out else "failure"
        complete_check_run(
            repo,
            token,
            check_run_id,
            conclusion,
            f"FAIL: {check_name}",
            f"$ {command}\n\nExit: {return_code}\n\nSTDOUT:\n{stdout}\n\nSTDERR:\n{stderr}",
        )
        if required:
            required_failures += 1

    if require_executed_check and executed_success == 0:
        required_failures += 1
        gate_check = create_check_run(repo, token, "reviewer-exec/profile-gate", head_sha, details_link)
        complete_check_run(
            repo,
            token,
            gate_check,
            "failure",
            "No executable reviewer checks ran",
            f"Profile `{profile_name}` requires at least one successful executable check.",
        )

    if required_failures == 0 and executed_success > 0:
        update_pr_label(repo, pr_number, token, add="S:verify-pass", remove="S:blocked")
    else:
        update_pr_label(repo, pr_number, token, remove="S:verify-pass")

    status = "pass" if required_failures == 0 else "fail"
    print(json.dumps({
        "pr": pr_number,
        "vertical": vertical,
        "risk": risk,
        "profile": profile_name,
        "executed_total": executed_total,
        "executed_success": executed_success,
        "required_failures": required_failures,
        "status": status,
    }))

    return 0 if required_failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
