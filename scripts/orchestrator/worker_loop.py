#!/usr/bin/env python3
"""
worker_loop.py

Consumes local queue jobs for one vertical and dispatches each issue.
Queue source:
    .metaos/jobs/queued/<vertical_key>/*.json

Usage:
    py scripts/orchestrator/worker_loop.py --vertical V:infra
    py scripts/orchestrator/worker_loop.py --vertical V:infra --once --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from telemetry import emit_metric_event

PY = 'py' if sys.platform == 'win32' else 'python3'
QUEUES_ROOT = Path('.metaos/jobs')
QUEUED_ROOT = QUEUES_ROOT / 'queued'
RUNNING_ROOT = QUEUES_ROOT / 'running'
DONE_ROOT = QUEUES_ROOT / 'done'
FAILED_ROOT = QUEUES_ROOT / 'failed'
IDEMPOTENCY_ROOT = QUEUES_ROOT / 'idempotency'
WORKTREES_ROOT = Path('.metaos/worktrees')
LOCKS_ROOT = Path('.metaos/locks')
DISPATCH_SCRIPT = Path('scripts/orchestrator/dispatch_worker.py')
STALE_LOCK_SECONDS = 60 * 60 * 6
STALE_WORKTREE_SECONDS = 60 * 60 * 24
STALE_RUNNING_SECONDS = 60 * 45

FAILURE_REASONS = {
    "timeout": "worker timed out during dispatch",
    "verify_fail": "verify command did not pass",
    "cli_fail": "worker cli failed before verify",
    "policy_invalid": "policy/runtime contract rejected dispatch",
}


def normalize_vertical(vertical: str) -> str:
    return vertical.replace(':', '_')


def run(cmd: list[str], cwd: Path | None = None, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=check, capture_output=capture, text=True)


def pick_next_job(vertical_key: str) -> Path | None:
    source_dir = QUEUED_ROOT / vertical_key
    source_dir.mkdir(parents=True, exist_ok=True)
    jobs = sorted(source_dir.glob('*.json'), key=lambda p: p.stat().st_mtime)
    return jobs[0] if jobs else None


def move_to_running(job_path: Path, vertical_key: str) -> Path:
    target_dir = RUNNING_ROOT / vertical_key
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / job_path.name
    job_path.replace(target)
    return target


def finish_job(job_path: Path, vertical_key: str, success: bool, payload: dict, exit_code: int, mode: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    destination_dir = (DONE_ROOT if success else FAILED_ROOT) / vertical_key
    destination_dir.mkdir(parents=True, exist_ok=True)
    issue_number = payload.get('issue_number', 'unknown')
    target = destination_dir / f'{issue_number}_{stamp}.json'

    payload['completed_at'] = datetime.now(timezone.utc).isoformat()
    payload['worker_exit_code'] = exit_code
    payload['worker_mode'] = mode
    payload.setdefault('failure_reason', '')
    if not success and not payload.get('failure_reason'):
        payload['failure_reason'] = infer_failure_reason(exit_code, mode)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')

    if job_path.exists():
        job_path.unlink()
    return target


def idempotency_index_path(vertical_key: str) -> Path:
    IDEMPOTENCY_ROOT.mkdir(parents=True, exist_ok=True)
    return IDEMPOTENCY_ROOT / f"{vertical_key}.json"


def load_idempotency_index(vertical_key: str) -> dict:
    path = idempotency_index_path(vertical_key)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return {}


def save_idempotency_index(vertical_key: str, data: dict) -> None:
    path = idempotency_index_path(vertical_key)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def already_processed(vertical_key: str, key: str | None) -> bool:
    if not key:
        return False
    index = load_idempotency_index(vertical_key)
    return key in index


def mark_processed(vertical_key: str, key: str | None, payload: dict) -> None:
    if not key:
        return
    index = load_idempotency_index(vertical_key)
    index[key] = {
        "issue_number": payload.get("issue_number"),
        "completed_at": payload.get("completed_at"),
        "attempt": payload.get("attempt", 1),
        "worker_exit_code": payload.get("worker_exit_code"),
    }
    save_idempotency_index(vertical_key, index)


def ensure_clean_worktree_path(path: Path) -> None:
    if path.exists():
        run(['git', 'worktree', 'remove', '--force', str(path)], check=False)


def cleanup_stale_lock(vertical_key: str) -> None:
    lock = lock_file_for(vertical_key)
    if not lock.exists():
        return
    age = time.time() - lock.stat().st_mtime
    if age < STALE_LOCK_SECONDS:
        return
    print(f"[worker] stale lock detected for {vertical_key}; removing")
    lock.unlink(missing_ok=True)


def cleanup_stale_worktrees(vertical_key: str) -> None:
    if not WORKTREES_ROOT.exists():
        return
    prefix = f"{vertical_key}_"
    now = time.time()
    stale_seconds = int(os.environ.get("METAOS_STALE_WORKTREE_SECONDS", str(STALE_WORKTREE_SECONDS)))
    for item in WORKTREES_ROOT.iterdir():
        if not item.is_dir() or not item.name.startswith(prefix):
            continue
        age = now - item.stat().st_mtime
        if age < stale_seconds:
            continue
        print(f"[worker] removing stale worktree {item}")
        run(['git', 'worktree', 'remove', '--force', str(item)], check=False)


def normalize_payload(payload: dict) -> dict:
    schema_version = str(payload.get("schema_version", "1.0"))
    normalized = dict(payload)
    normalized["schema_version"] = schema_version
    normalized.setdefault("attempt", 0)
    normalized.setdefault("execution_lane", "metaos")
    if schema_version == "1.0":
        # Backward-compatible migration path from pre-lane payload.
        normalized["schema_version"] = "1.1"
    return normalized


def recover_orphaned_running_jobs(vertical_key: str) -> int:
    source_dir = RUNNING_ROOT / vertical_key
    source_dir.mkdir(parents=True, exist_ok=True)
    target_dir = QUEUED_ROOT / vertical_key
    target_dir.mkdir(parents=True, exist_ok=True)
    recovered = 0
    now = time.time()
    stale_seconds = int(os.environ.get("METAOS_STALE_RUNNING_SECONDS", str(STALE_RUNNING_SECONDS)))
    for item in source_dir.glob("*.json"):
        age = now - item.stat().st_mtime
        if age < stale_seconds:
            continue
        try:
            payload = json.loads(item.read_text(encoding="utf-8-sig"))
        except Exception:
            payload = {"issue_number": item.stem}
        payload["recovered_from_running"] = True
        payload["recovered_at"] = datetime.now(timezone.utc).isoformat()
        payload.setdefault("failure_reason", FAILURE_REASONS["timeout"])
        target = target_dir / item.name
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        item.unlink(missing_ok=True)
        recovered += 1
    return recovered


def infer_failure_reason(exit_code: int, mode: str) -> str:
    if mode == "dry-run":
        return ""
    if exit_code == 124:
        return FAILURE_REASONS["timeout"]
    if exit_code in (3, 4):
        return FAILURE_REASONS["verify_fail"]
    if exit_code == 5:
        return FAILURE_REASONS["policy_invalid"]
    return FAILURE_REASONS["cli_fail"]


def run_dispatch_in_worktree(issue_number: int, vertical_key: str) -> int:
    WORKTREES_ROOT.mkdir(parents=True, exist_ok=True)
    worktree_path = WORKTREES_ROOT / f'{vertical_key}_{issue_number}'

    ensure_clean_worktree_path(worktree_path)
    # Use detached checkout to avoid conflicts with the main branch already checked out by Actions.
    add = run(['git', 'worktree', 'add', '--detach', str(worktree_path), 'HEAD'], check=False)
    if add.returncode != 0:
        print(f'[worker] failed to create worktree {worktree_path} (exit {add.returncode})')
        return add.returncode

    try:
        dispatch_cmd = [PY, str(DISPATCH_SCRIPT), str(issue_number)]
        result = run(dispatch_cmd, cwd=worktree_path, check=False)
        return result.returncode
    finally:
        run(['git', 'worktree', 'remove', '--force', str(worktree_path)], check=False)


def run_dispatch_direct(issue_number: int) -> int:
    result = run([PY, str(DISPATCH_SCRIPT), str(issue_number)], check=False)
    return result.returncode


def detect_repo() -> str | None:
    env = os.environ.get('GITHUB_REPOSITORY')
    if env:
        return env
    result = run(['git', 'remote', 'get-url', 'origin'], check=False, capture=True)
    if result.returncode != 0:
        return None
    match = re.search(r"github\\.com[:/]([^/]+/[^/.]+?)(\\.git)?$", (result.stdout or '').strip())
    if match:
        return match.group(1)
    return None


def mark_issue_stalled(issue_number: int, reason: str) -> None:
    repo = detect_repo()
    if not repo:
        return
    run(['gh', 'issue', 'edit', str(issue_number), '--repo', repo, '--remove-label', 'S:queued'], check=False)
    run(['gh', 'issue', 'edit', str(issue_number), '--repo', repo, '--remove-label', 'S:in-progress'], check=False)
    run(['gh', 'issue', 'edit', str(issue_number), '--repo', repo, '--add-label', 'S:stalled'], check=False)
    run(
        [
            'gh',
            'issue',
            'comment',
            str(issue_number),
            '--repo',
            repo,
            '--body',
            f'Worker loop failed before dispatch completion (exit={reason}). Marking `S:stalled`.',
        ],
        check=False,
    )


def lock_file_for(vertical_key: str) -> Path:
    LOCKS_ROOT.mkdir(parents=True, exist_ok=True)
    return LOCKS_ROOT / f'worker_{vertical_key}.lock'


def acquire_worker_lock(vertical_key: str) -> Path | None:
    lock_path = lock_file_for(vertical_key)
    if lock_path.exists():
        try:
            payload = json.loads(lock_path.read_text(encoding='utf-8'))
            pid = payload.get('pid')
        except Exception:
            pid = 'unknown'
        print(f'[worker] lock exists for {vertical_key} (pid={pid}); exiting to avoid duplicate worker')
        return None

    lock_path.write_text(json.dumps({
        'pid': os.getpid(),
        'vertical_key': vertical_key,
        'started_at': datetime.now(timezone.utc).isoformat(),
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    return lock_path


def release_worker_lock(lock_path: Path | None) -> None:
    if lock_path and lock_path.exists():
        lock_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--vertical', required=True, help='Vertical label, e.g. V:infra')
    parser.add_argument('--poll-seconds', type=int, default=10)
    parser.add_argument('--once', action='store_true', help='Process at most one job and exit')
    parser.add_argument('--dry-run', action='store_true', help='Do not call dispatch_worker; mark as done')
    parser.add_argument('--no-worktree', action='store_true', help='Run dispatch in current repo instead of isolated worktree')
    parser.add_argument('--allow-multi', action='store_true', help='Disable single-instance lock protection')
    parser.add_argument('--max-jobs', type=int, default=1, help='Maximum jobs to process in this invocation when --once is set')
    args = parser.parse_args()

    vertical_key = normalize_vertical(args.vertical)
    print(f'[worker] vertical={args.vertical} key={vertical_key} once={args.once} dry_run={args.dry_run}')
    cleanup_stale_lock(vertical_key)
    cleanup_stale_worktrees(vertical_key)
    recovered = recover_orphaned_running_jobs(vertical_key)
    if recovered:
        print(f"[worker] recovered {recovered} orphaned running job(s)")

    lock_path = None
    processed = 0
    if not args.allow_multi:
        lock_path = acquire_worker_lock(vertical_key)
        if lock_path is None:
            return 0

    try:
        while True:
            job = pick_next_job(vertical_key)
            if not job:
                if args.once:
                    print('[worker] no job available')
                    return 0
                time.sleep(max(args.poll_seconds, 1))
                continue

            running_job = move_to_running(job, vertical_key)
            payload = normalize_payload(json.loads(running_job.read_text(encoding='utf-8-sig')))
            payload['attempt'] = int(payload.get('attempt', 0)) + 1
            issue_number = int(payload['issue_number'])
            print(f"[worker] picked #{issue_number} {payload.get('title', '')}")
            idempotency_key = payload.get('idempotency_key')

            if already_processed(vertical_key, idempotency_key):
                print(f"[worker] idempotency hit for #{issue_number} key={idempotency_key}; skipping duplicate")
                final_path = finish_job(running_job, vertical_key, True, payload, 0, 'deduplicated')
                emit_metric_event(
                    {
                        "event": "worker_deduplicated",
                        "issue": issue_number,
                        "pr": None,
                        "state_from": "S:queued",
                        "state_to": "S:queued",
                        "vertical": payload.get("vertical", args.vertical),
                        "risk": next((label for label in payload.get("labels", []) if str(label).startswith("R:")), "R:low"),
                        "duration_sec": 0,
                        "cost_estimate": 0,
                        "attempt": payload["attempt"],
                        "idempotency_key": idempotency_key,
                    }
                )
                print(f"[worker] duplicate payload archived -> {final_path}")
                if args.once:
                    processed += 1
                    if processed >= max(1, args.max_jobs):
                        return 0
                continue

            if args.dry_run:
                print(f'[worker] dry-run: issue #{issue_number} would be dispatched now')
                exit_code = 0
                mode = 'dry-run'
            else:
                mode = 'direct' if args.no_worktree else 'isolated-worktree'
                if args.no_worktree:
                    exit_code = run_dispatch_direct(issue_number)
                else:
                    exit_code = run_dispatch_in_worktree(issue_number, vertical_key)

            success = exit_code == 0
            final_path = finish_job(running_job, vertical_key, success, payload, exit_code, mode)
            if success:
                mark_processed(vertical_key, idempotency_key, payload)
            else:
                mark_issue_stalled(issue_number, str(exit_code))
            print(f"[worker] finished #{issue_number} success={success} -> {final_path}")
            emit_metric_event(
                {
                    "event": "worker_finished",
                    "issue": issue_number,
                    "pr": None,
                    "state_from": "S:queued",
                    "state_to": "S:in-review" if success else "S:blocked",
                    "vertical": payload.get("vertical", args.vertical),
                    "risk": next((label for label in payload.get("labels", []) if str(label).startswith("R:")), "R:low"),
                    "duration_sec": 0,
                    "cost_estimate": 0,
                    "attempt": payload["attempt"],
                    "exit_code": exit_code,
                }
            )

            if args.once:
                return 0 if success else 1
    finally:
        release_worker_lock(lock_path)


if __name__ == '__main__':
    raise SystemExit(main())
