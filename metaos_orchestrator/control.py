from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ORCH = ROOT / "scripts" / "orchestrator"
CONTROL_SCRIPT = ORCH / "autonomous_noc_control.py"
AUTONOC_SCRIPT = ORCH / "autonomous_noc.py"


def _run(cmd: list[str], extra_env: dict[str, str] | None = None) -> dict[str, Any]:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, env=env, check=False)
    payload: dict[str, Any] = {
        "cmd": cmd,
        "exit_code": proc.returncode,
        "stdout": (proc.stdout or "").strip(),
        "stderr": (proc.stderr or "").strip(),
        "ok": proc.returncode == 0,
    }
    return payload


def control_start(repo: str = "", interval_sec: int = 1800, fail_fast_after: int = 5) -> dict[str, Any]:
    cmd = [
        sys.executable,
        str(CONTROL_SCRIPT),
        "start",
        "--interval-sec",
        str(max(5, interval_sec)),
        "--fail-fast-after",
        str(max(1, fail_fast_after)),
    ]
    if repo:
        cmd.extend(["--repo", repo])
    return _run(cmd)


def control_stop(timeout_sec: int = 15) -> dict[str, Any]:
    return _run([sys.executable, str(CONTROL_SCRIPT), "stop", "--timeout-sec", str(max(1, timeout_sec))])


def control_status(verbose: bool = False) -> dict[str, Any]:
    cmd = [sys.executable, str(CONTROL_SCRIPT), "status"]
    if verbose:
        cmd.append("--verbose")
    return _run(cmd)


def control_sweep(repo: str = "") -> dict[str, Any]:
    cmd = [sys.executable, str(AUTONOC_SCRIPT), "--allow-failures"]
    if repo:
        cmd.extend(["--repo", repo])
    return _run(cmd)


def pilot_run(hours: int = 72, repo: str = "") -> dict[str, Any]:
    # Pilot profile: start daemon with 30-minute interval and watchdog semantics.
    interval = 1800
    max_cycles = max(1, int((hours * 3600) / interval))
    cmd = [
        sys.executable,
        str(ORCH / "autonomous_noc_daemon.py"),
        "--interval-sec",
        str(interval),
        "--max-cycles",
        str(max_cycles),
        "--fail-fast-after",
        "5",
    ]
    if repo:
        cmd.extend(["--repo", repo])
    return _run(cmd)


def print_json(data: dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))
