#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


def parse_slos(path: Path) -> dict:
    data: dict[str, float] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.endswith(":"):
            continue
        if ":" not in line:
            continue
        key, value = [part.strip() for part in line.split(":", 1)]
        try:
            data[key] = float(value)
        except ValueError:
            continue
    return data


def load_events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    events: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def percentile(values: list[int], p: float) -> int:
    if not values:
        return 0
    sorted_values = sorted(values)
    idx = int((len(sorted_values) - 1) * p)
    return sorted_values[idx]


def main() -> int:
    slos = parse_slos(Path("policies/slos.yml"))
    events = load_events(Path("docs/metrics/events.jsonl"))
    if not events:
        print("slo-check: no events to evaluate")
        return 0

    verify_events = [e for e in events if e.get("event") == "dispatch_complete"]
    blocked_events = [e for e in events if e.get("state_to") == "S:blocked"]
    cycle_events = [int(e.get("duration_sec", 0)) for e in verify_events if int(e.get("duration_sec", 0)) > 0]

    first_pass_rate = 0.0
    if verify_events:
        first_pass = [e for e in verify_events if int(e.get("verify_attempts", 1)) == 1]
        first_pass_rate = len(first_pass) / len(verify_events)

    blocked_rate = len(blocked_events) / max(len(events), 1)
    cycle_p95 = percentile(cycle_events, 0.95) if cycle_events else 0

    checks = [
        ("first_pass_verify_min", first_pass_rate, ">="),
        ("blocked_rate_max", blocked_rate, "<="),
        ("cycle_time_p95_sec_max", cycle_p95, "<="),
    ]

    failed = []
    for key, value, op in checks:
        target = slos.get(key)
        if target is None:
            continue
        if op == ">=" and value < target:
            failed.append(f"{key}: actual={value:.4f} target>={target:.4f}")
        if op == "<=" and value > target:
            failed.append(f"{key}: actual={value:.4f} target<={target:.4f}")

    payload = {
        "first_pass_rate": first_pass_rate,
        "blocked_rate": blocked_rate,
        "cycle_time_p95_sec": cycle_p95,
        "events": len(events),
        "failed": failed,
    }
    print(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        )
    )

    if failed and os.environ.get("SLO_CHECK_CREATE_ISSUE", "false").lower() in {"1", "true", "yes"}:
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        if repo:
            title = f"[System:improvement][R:med] SLO breach {Path('policies/slos.yml').name}"
            body = "SLO checker detected breaches:\n\n" + "\n".join(f"- {item}" for item in failed)
            cmd = [
                "gh",
                "issue",
                "create",
                "--repo",
                repo,
                "--title",
                title,
                "--body",
                body,
                "--label",
                "System:improvement",
                "--label",
                "System:metrics",
                "--label",
                "V:infra",
                "--label",
                "R:med",
                "--label",
                "S:ready-for-agent",
            ]
            subprocess.run(cmd, check=False, capture_output=True, text=True)

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
