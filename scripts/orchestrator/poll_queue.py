#!/usr/bin/env python3
"""
poll_queue.py

Canonical queue poller: discovers issues labeled S:ready-for-agent and enqueues
them into vertical local queues consumed by worker_loop.py terminals.

Usage:
    py scripts/orchestrator/poll_queue.py          (Windows)
    python3 scripts/orchestrator/poll_queue.py     (macOS/Linux)

Requirements:
    gh CLI authenticated
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from state_machine import current_state, transition_labels
from telemetry import emit_metric_event
from validate_task_card import validate_body

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
PY = "py" if sys.platform == "win32" else "python3"
LOGS_DIR = Path(".metaos/logs")
JOBS_ROOT = Path(".metaos/jobs")
QUEUED_ROOT = JOBS_ROOT / "queued"
RUNNING_ROOT = JOBS_ROOT / "running"
LOCKS_ROOT = Path(".metaos/locks")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run(cmd: list[str], check=True, capture=False) -> subprocess.CompletedProcess:
    use_shell = sys.platform == "win32"
    actual_cmd = " ".join(cmd) if use_shell else cmd
    return subprocess.run(
        actual_cmd,
        check=check,
        capture_output=capture,
        text=True,
        shell=use_shell,
    )


def detect_repo() -> str:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    result = run(["git", "remote", "get-url", "origin"], capture=True)
    url = result.stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", url)
    if m:
        return m.group(1)
    raise RuntimeError("Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo")


def get_log_path() -> Path:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y%m%d")
    return LOGS_DIR / f"poll_{today}.log"


def log_message(message: str) -> None:
    log_path = get_log_path()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


def list_ready_issues(repo: str) -> list[dict]:
    cmd = [
        "gh", "issue", "list",
        "--label", "S:ready-for-agent",
        "--json", "number,title,labels,url,body,updatedAt",
        "--repo", repo,
        "--state", "open",
        "--limit", "100",
    ]
    result = run(cmd, capture=True)
    return json.loads(result.stdout)


def extract_vertical(labels: list[dict]) -> str:
    for label in labels:
        name = label.get("name", "")
        if name.startswith("V:"):
            return name
    return "V:infra"


def extract_execution_lane(body: str) -> str:
    match = re.search(r"\*\*Execution Lane\*\*:\s*`?([^\n`]+)`?", body or "", flags=re.IGNORECASE)
    lane = (match.group(1).strip() if match else "metaos").lower()
    if lane not in {"metaos", "tinyclaw", "dual", "canary"}:
        return "metaos"
    return lane


def normalize_vertical(vertical: str) -> str:
    return vertical.replace(":", "_")


def is_already_active(vertical_key: str, issue_number: int) -> bool:
    queued = QUEUED_ROOT / vertical_key / f"{issue_number}.json"
    running = RUNNING_ROOT / vertical_key / f"{issue_number}.json"
    return queued.exists() or running.exists()


def enqueue_issue(issue: dict, vertical: str) -> Path:
    vertical_key = normalize_vertical(vertical)
    target_dir = QUEUED_ROOT / vertical_key
    target_dir.mkdir(parents=True, exist_ok=True)
    issue_number = int(issue["number"])
    target_file = target_dir / f"{issue_number}.json"
    queued_at_utc = datetime.now(timezone.utc).isoformat()
    updated_at = issue.get("updatedAt", "")
    idempotency_key = f"{issue_number}:{updated_at}" if updated_at else f"{issue_number}:ready"
    payload = {
        "schema_version": "1.1",
        "idempotency_key": idempotency_key,
        "issue_number": issue_number,
        "title": issue.get("title", ""),
        "url": issue.get("url", ""),
        "vertical": vertical,
        "execution_lane": extract_execution_lane(issue.get("body", "")),
        "labels": [label.get("name", "") for label in issue.get("labels", [])],
        "queued_at_utc": queued_at_utc,
        "attempt": 0,
    }
    target_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target_file


def transition_issue_state(repo: str, issue: dict, target: str) -> tuple[bool, str]:
    issue_number = int(issue["number"])
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    ok, new_labels, reason = transition_labels(labels, target)
    if not ok:
        return False, reason

    current = current_state(labels)
    if current:
        run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--remove-label", current], check=False)
    run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--add-label", target], check=False)
    issue["labels"] = [{"name": label} for label in new_labels]
    return True, "ok"


def fail_task_card(repo: str, issue: dict, missing: list[str]) -> None:
    issue_number = int(issue["number"])
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    if "S:ready-for-agent" in labels:
        run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--remove-label", "S:ready-for-agent"], check=False)
    if "S:needs-task-card" not in labels:
        run(["gh", "issue", "edit", str(issue_number), "--repo", repo, "--add-label", "S:needs-task-card"], check=False)
    body = "Task Card incompleta. Faltan secciones:\n" + "\n".join(f"- {item}" for item in missing)
    run(["gh", "issue", "comment", str(issue_number), "--repo", repo, "--body", body], check=False)


def acquire_router_lock() -> Path | None:
    LOCKS_ROOT.mkdir(parents=True, exist_ok=True)
    lock_file = LOCKS_ROOT / "queue_router.lock"
    if lock_file.exists():
        try:
            lock_data = json.loads(lock_file.read_text(encoding="utf-8"))
            pid = lock_data.get("pid")
        except Exception:
            pid = "unknown"
        print(f"[poll] router lock exists (pid={pid}); exiting duplicate instance")
        return None

    lock_file.write_text(json.dumps({
        "pid": os.getpid(),
        "started_at": datetime.now().astimezone().isoformat(),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return lock_file


def release_router_lock(lock_file: Path | None) -> None:
    if lock_file and lock_file.exists():
        lock_file.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    lock_file = acquire_router_lock()
    if lock_file is None:
        return 0

    repo = detect_repo()
    try:
        print(f"[poll] Repo: {repo}")
        log_message(f"Poll started — repo: {repo}")

        # AC1
        issues = list_ready_issues(repo)

        # AC4
        if not issues:
            print("[poll] queue empty")
            log_message("Queue empty, nothing to dispatch")
            return 0

        print(f"[poll] Found {len(issues)} issue(s) ready for enqueue")

        enqueued = 0
        skipped = 0
        for issue in issues:
            number = issue["number"]
            vertical = extract_vertical(issue.get("labels", []))
            vertical_key = normalize_vertical(vertical)
            if is_already_active(vertical_key, int(number)):
                skipped += 1
                msg = f"Issue #{number} already active in {vertical}; skipped"
                print(f"[poll] {msg}")
                log_message(msg)
                continue

            missing = validate_body(issue.get("body", ""))
            if missing:
                fail_task_card(repo, issue, missing)
                skipped += 1
                msg = f"Issue #{number} invalid task card; moved to S:needs-task-card"
                print(f"[poll] {msg}")
                log_message(msg)
                emit_metric_event({
                    "event": "task_card_invalid",
                    "issue": number,
                    "vertical": vertical,
                    "risk": next((l.get("name") for l in issue.get("labels", []) if l.get("name", "").startswith("R:")), "R:low"),
                    "state_from": "S:ready-for-agent",
                    "state_to": "S:needs-task-card",
                    "duration_sec": 0,
                    "cost_estimate": 0,
                })
                continue

            moved, reason = transition_issue_state(repo, issue, "S:queued")
            if not moved:
                skipped += 1
                msg = f"Issue #{number} transition rejected ({reason}); skipped"
                print(f"[poll] {msg}")
                log_message(msg)
                continue

            path = enqueue_issue(issue, vertical)
            enqueued += 1
            msg = f"Issue #{number} queued for {vertical} at {path}"
            print(f"[poll] {msg}")
            log_message(msg)
            emit_metric_event({
                "event": "issue_queued",
                "issue": number,
                "vertical": vertical,
                "risk": next((l.get("name") for l in issue.get("labels", []) if l.get("name", "").startswith("R:")), "R:low"),
                "state_from": "S:ready-for-agent",
                "state_to": "S:queued",
                "duration_sec": 0,
                "cost_estimate": 0,
            })

        log_message(f"Poll finished (enqueued={enqueued}, skipped={skipped})")
        return 0
    finally:
        release_router_lock(lock_file)


if __name__ == "__main__":
    raise SystemExit(main())
