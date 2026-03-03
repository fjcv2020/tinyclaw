#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PID_FILE = Path(".metaos/planner/autonomous_noc_daemon.pid")
HEARTBEAT_FILE = Path(".metaos/planner/autonomous_noc_daemon_heartbeat.json")
SUMMARY_FILE = Path(".metaos/planner/autonomous_noc_daemon_last.json")
RUNS_LOG = Path(".metaos/planner/autonomous_noc_daemon_runs.jsonl")
STDOUT_LOG = Path(".metaos/planner/autonomous_noc_daemon.log")
STDERR_LOG = Path(".metaos/planner/autonomous_noc_daemon.err.log")


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def read_pid_file() -> int:
    if not PID_FILE.exists():
        return 0
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return 0


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def find_running_pid() -> int:
    pid = read_pid_file()
    if is_pid_alive(pid):
        return pid
    # Fallback discover for orphan processes without PID file.
    try:
        result = subprocess.run(
            ["pgrep", "-f", "scripts/orchestrator/autonomous_noc_daemon.py"],
            check=False,
            capture_output=True,
            text=True,
        )
        for line in (result.stdout or "").splitlines():
            line = line.strip()
            if line.isdigit():
                found = int(line)
                if is_pid_alive(found):
                    return found
    except Exception:
        return 0
    return 0


def write_pid(pid: int) -> None:
    ensure_parent(PID_FILE)
    PID_FILE.write_text(str(pid), encoding="utf-8")


def remove_pid() -> None:
    PID_FILE.unlink(missing_ok=True)


def queue_counts() -> dict[str, dict[str, int] | int]:
    root = Path(".metaos/jobs")
    result: dict[str, dict[str, int] | int] = {"total": 0, "by_state": {}}
    states = ["queued", "running", "done", "failed"]
    by_state: dict[str, int] = {}
    total = 0
    for state in states:
        state_dir = root / state
        count = 0
        if state_dir.exists():
            count = sum(1 for _ in state_dir.glob("**/*.json"))
        by_state[state] = count
        total += count
    result["total"] = total
    result["by_state"] = by_state
    return result


def heartbeat_age_seconds() -> int:
    payload = read_json(HEARTBEAT_FILE)
    timestamp = str(payload.get("timestamp_utc", "")).strip()
    if not timestamp:
        return -1
    try:
        delta = datetime.now(timezone.utc) - parse_utc(timestamp)
        return int(delta.total_seconds())
    except Exception:
        return -1


def summarize_last_summary(summary: dict) -> dict:
    if not isinstance(summary, dict):
        return {}
    return {
        "timestamp_utc": summary.get("timestamp_utc", ""),
        "status": summary.get("status", ""),
        "failed_steps": summary.get("failed_steps", []),
        "error": summary.get("error", ""),
        "steps_count": len(summary.get("steps", [])) if isinstance(summary.get("steps"), list) else 0,
    }


def render_status(verbose: bool = False) -> dict:
    pid = find_running_pid()
    if pid and read_pid_file() != pid:
        write_pid(pid)

    hb = read_json(HEARTBEAT_FILE)
    summary = read_json(SUMMARY_FILE)
    last_run = {}
    if RUNS_LOG.exists():
        lines = [line for line in RUNS_LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
        if lines:
            try:
                parsed = json.loads(lines[-1])
                if isinstance(parsed, dict):
                    last_run = parsed
            except json.JSONDecodeError:
                last_run = {}

    payload = {
        "timestamp_utc": iso_utc_now(),
        "daemon_running": bool(pid),
        "daemon_pid": pid,
        "heartbeat_age_sec": heartbeat_age_seconds(),
        "heartbeat": hb,
        "last_cycle": last_run,
        "last_summary": summary if verbose else summarize_last_summary(summary),
        "queues": queue_counts(),
        "paths": {
            "pid": str(PID_FILE),
            "heartbeat": str(HEARTBEAT_FILE),
            "summary": str(SUMMARY_FILE),
            "stdout_log": str(STDOUT_LOG),
            "stderr_log": str(STDERR_LOG),
        },
    }
    return payload


def start_daemon(repo: str, interval_sec: int, fail_fast_after: int, planner_dry_run: bool, worker_dry_run: bool) -> dict:
    existing = find_running_pid()
    if existing:
        return {"action": "start", "status": "already-running", "pid": existing}

    ensure_parent(STDOUT_LOG)
    out = STDOUT_LOG.open("a", encoding="utf-8")
    err = STDERR_LOG.open("a", encoding="utf-8")
    cmd = [
        sys.executable or "python3",
        "scripts/orchestrator/autonomous_noc_daemon.py",
        "--interval-sec",
        str(max(5, interval_sec)),
        "--fail-fast-after",
        str(max(1, fail_fast_after)),
        "--repo",
        repo,
        "--summary-out",
        str(SUMMARY_FILE),
    ]
    if planner_dry_run:
        cmd.append("--planner-dry-run")
    if worker_dry_run:
        cmd.append("--worker-dry-run")
    cmd.append("--allow-failures")

    proc = subprocess.Popen(
        cmd,
        stdout=out,
        stderr=err,
        cwd=str(Path(".").resolve()),
        start_new_session=True,
        env=os.environ.copy(),
        text=True,
    )
    write_pid(proc.pid)
    return {"action": "start", "status": "started", "pid": proc.pid}


def stop_daemon(timeout_sec: int = 15) -> dict:
    pid = find_running_pid()
    if not pid:
        remove_pid()
        return {"action": "stop", "status": "not-running", "pid": 0}

    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        remove_pid()
        return {"action": "stop", "status": "not-running", "pid": 0}

    deadline = time.time() + max(1, timeout_sec)
    while time.time() < deadline:
        if not is_pid_alive(pid):
            remove_pid()
            return {"action": "stop", "status": "stopped", "pid": pid}
        time.sleep(0.5)

    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    remove_pid()
    return {"action": "stop", "status": "killed", "pid": pid}


def watchdog(repo: str, interval_sec: int, fail_fast_after: int, max_stale_heartbeat_sec: int, planner_dry_run: bool, worker_dry_run: bool) -> dict:
    status = render_status()
    running = bool(status.get("daemon_running"))
    heartbeat_age = int(status.get("heartbeat_age_sec", -1))
    needs_restart = False
    reason = ""
    if not running:
        needs_restart = True
        reason = "daemon-not-running"
    elif heartbeat_age < 0:
        needs_restart = True
        reason = "missing-heartbeat"
    elif heartbeat_age > max_stale_heartbeat_sec:
        needs_restart = True
        reason = f"stale-heartbeat-{heartbeat_age}s"

    if not needs_restart:
        return {
            "action": "watchdog",
            "status": "healthy",
            "daemon_pid": status.get("daemon_pid", 0),
            "heartbeat_age_sec": heartbeat_age,
        }

    stop_payload = stop_daemon(timeout_sec=10)
    start_payload = start_daemon(
        repo=repo,
        interval_sec=interval_sec,
        fail_fast_after=fail_fast_after,
        planner_dry_run=planner_dry_run,
        worker_dry_run=worker_dry_run,
    )
    return {
        "action": "watchdog",
        "status": "restarted",
        "reason": reason,
        "stop": stop_payload,
        "start": start_payload,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Control utility for autonomous_noc_daemon.")
    sub = parser.add_subparsers(dest="command", required=True)

    start_cmd = sub.add_parser("start")
    start_cmd.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "fjcv2020/MetaOS"))
    start_cmd.add_argument("--interval-sec", type=int, default=int(os.environ.get("AUTONOC_INTERVAL_SEC", "1800")))
    start_cmd.add_argument("--fail-fast-after", type=int, default=int(os.environ.get("AUTONOC_FAIL_FAST_AFTER", "5")))
    start_cmd.add_argument("--planner-dry-run", action="store_true")
    start_cmd.add_argument("--worker-dry-run", action="store_true")

    stop_cmd = sub.add_parser("stop")
    stop_cmd.add_argument("--timeout-sec", type=int, default=15)

    status_cmd = sub.add_parser("status")
    status_cmd.add_argument("--verbose", action="store_true")

    wd = sub.add_parser("watchdog")
    wd.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "fjcv2020/MetaOS"))
    wd.add_argument("--interval-sec", type=int, default=int(os.environ.get("AUTONOC_INTERVAL_SEC", "1800")))
    wd.add_argument("--fail-fast-after", type=int, default=int(os.environ.get("AUTONOC_FAIL_FAST_AFTER", "5")))
    wd.add_argument("--max-stale-heartbeat-sec", type=int, default=3600)
    wd.add_argument("--planner-dry-run", action="store_true")
    wd.add_argument("--worker-dry-run", action="store_true")

    args = parser.parse_args()

    if args.command == "start":
        payload = start_daemon(
            repo=args.repo,
            interval_sec=args.interval_sec,
            fail_fast_after=args.fail_fast_after,
            planner_dry_run=args.planner_dry_run,
            worker_dry_run=args.worker_dry_run,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "stop":
        payload = stop_daemon(timeout_sec=args.timeout_sec)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "status":
        print(json.dumps(render_status(verbose=args.verbose), ensure_ascii=False, indent=2))
        return 0

    if args.command == "watchdog":
        payload = watchdog(
            repo=args.repo,
            interval_sec=args.interval_sec,
            fail_fast_after=args.fail_fast_after,
            max_stale_heartbeat_sec=max(60, args.max_stale_heartbeat_sec),
            planner_dry_run=args.planner_dry_run,
            worker_dry_run=args.worker_dry_run,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
