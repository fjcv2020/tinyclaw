#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run autonomous_noc.py in a long-running loop for sustained autonomous operation."
    )
    parser.add_argument("--interval-sec", type=int, default=1800, help="Seconds between cycles.")
    parser.add_argument("--max-cycles", type=int, default=0, help="0 means infinite loop.")
    parser.add_argument("--fail-fast-after", type=int, default=5, help="Stop after N consecutive failed cycles.")
    parser.add_argument("--summary-out", default=".metaos/planner/autonomous_noc_last.json")
    parser.add_argument("--planner-dry-run", action="store_true")
    parser.add_argument("--worker-dry-run", action="store_true")
    parser.add_argument("--allow-failures", action="store_true")
    parser.add_argument("--repo", default="")
    args = parser.parse_args()

    py = sys.executable or "python3"
    runs_log = Path(".metaos/planner/autonomous_noc_daemon_runs.jsonl")
    heartbeat = Path(".metaos/planner/autonomous_noc_daemon_heartbeat.json")
    runs_log.parent.mkdir(parents=True, exist_ok=True)

    consecutive_failures = 0
    cycle = 0
    while True:
        cycle += 1
        cmd = [py, "scripts/orchestrator/autonomous_noc.py", "--summary-out", args.summary_out]
        if args.planner_dry_run:
            cmd.append("--planner-dry-run")
        if args.worker_dry_run:
            cmd.append("--worker-dry-run")
        if args.allow_failures:
            cmd.append("--allow-failures")
        if args.repo:
            cmd.extend(["--repo", args.repo])

        started = time.time()
        result = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy())
        elapsed = int(time.time() - started)
        ok = result.returncode == 0
        if ok:
            consecutive_failures = 0
        else:
            consecutive_failures += 1

        record = {
            "timestamp_utc": iso_utc_now(),
            "cycle": cycle,
            "ok": ok,
            "exit_code": result.returncode,
            "elapsed_sec": elapsed,
            "consecutive_failures": consecutive_failures,
            "summary_out": args.summary_out,
        }
        with runs_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        heartbeat.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

        print(json.dumps(record, ensure_ascii=False))

        if args.max_cycles > 0 and cycle >= args.max_cycles:
            return 0
        if args.fail_fast_after > 0 and consecutive_failures >= args.fail_fast_after:
            return 2

        sleep_for = max(5, args.interval_sec)
        time.sleep(sleep_for)


if __name__ == "__main__":
    raise SystemExit(main())
