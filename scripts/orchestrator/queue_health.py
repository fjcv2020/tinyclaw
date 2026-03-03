#!/usr/bin/env python3
"""
queue_health.py

Queue/lock health check for autonomous orchestration.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path


QUEUES_ROOT = Path(".metaos/jobs")
LOCKS_ROOT = Path(".metaos/locks")
REPORT_PATH = Path(".metaos/jobs/health/latest.json")


def count_jobs(root: Path) -> int:
    if not root.exists():
        return 0
    return len(list(root.rglob("*.json")))


def stale_lock_files(stale_seconds: int) -> list[str]:
    if not LOCKS_ROOT.exists():
        return []
    now = time.time()
    stale: list[str] = []
    for lock in LOCKS_ROOT.glob("*.lock"):
        if now - lock.stat().st_mtime > stale_seconds:
            stale.append(str(lock))
    return sorted(stale)


def build_report(stale_lock_seconds: int, max_running_jobs: int) -> tuple[dict, bool]:
    queued = count_jobs(QUEUES_ROOT / "queued")
    running = count_jobs(QUEUES_ROOT / "running")
    failed = count_jobs(QUEUES_ROOT / "failed")
    done = count_jobs(QUEUES_ROOT / "done")
    stale_locks = stale_lock_files(stale_lock_seconds)
    healthy = (running <= max_running_jobs) and not stale_locks
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "queued_jobs": queued,
        "running_jobs": running,
        "failed_jobs": failed,
        "done_jobs": done,
        "stale_lock_files": stale_locks,
        "max_running_jobs": max_running_jobs,
        "healthy": healthy,
    }
    return report, healthy


def save_report(report: dict) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    stale_lock_seconds = int(os.environ.get("QUEUE_HEALTH_STALE_LOCK_SECONDS", "3600"))
    max_running_jobs = int(os.environ.get("QUEUE_HEALTH_MAX_RUNNING_JOBS", "20"))
    report, healthy = build_report(stale_lock_seconds=stale_lock_seconds, max_running_jobs=max_running_jobs)
    save_report(report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if healthy else 1


if __name__ == "__main__":
    raise SystemExit(main())
