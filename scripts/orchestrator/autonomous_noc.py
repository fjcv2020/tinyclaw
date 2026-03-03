#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _run_capture(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def detect_repo_from_git() -> str:
    result = _run_capture(["git", "remote", "get-url", "origin"])
    if result.returncode != 0:
        return ""
    remote = (result.stdout or "").strip()
    if "github.com" not in remote:
        return ""
    tail = remote.split("github.com", 1)[-1].lstrip(":/")
    repo = tail[:-4] if tail.endswith(".git") else tail
    if repo.count("/") != 1:
        return ""
    return repo


def detect_token_from_gh_auth() -> str:
    result = _run_capture(["gh", "auth", "token"])
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def resolve_github_context(env: dict[str, str]) -> dict[str, str]:
    resolved = dict(env)
    repo = (resolved.get("GITHUB_REPOSITORY") or "").strip()
    if not repo:
        repo = detect_repo_from_git()
        if repo:
            resolved["GITHUB_REPOSITORY"] = repo

    token = (resolved.get("GITHUB_TOKEN") or resolved.get("GH_TOKEN") or "").strip()
    if not token:
        token = detect_token_from_gh_auth()
        if token:
            # Keep both names to maximize compatibility across scripts/workflows.
            resolved["GH_TOKEN"] = token
            resolved["GITHUB_TOKEN"] = token
    return resolved


def run_step(
    name: str,
    cmd: list[str],
    env: dict[str, str],
    allow_fail: bool = False,
    ok_codes: set[int] | None = None,
) -> dict:
    start = datetime.now(timezone.utc)
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    end = datetime.now(timezone.utc)
    elapsed = int((end - start).total_seconds())
    accepted = ok_codes if ok_codes is not None else {0}
    ok = result.returncode in accepted
    payload = {
        "name": name,
        "cmd": cmd,
        "exit_code": result.returncode,
        "elapsed_sec": elapsed,
        "ok": ok,
        "stdout_tail": (result.stdout or "")[-1200:],
        "stderr_tail": (result.stderr or "")[-1200:],
    }
    if not ok and not allow_fail:
        raise RuntimeError(f"{name} failed (exit {result.returncode})")
    return payload


def latest_guarded_batch() -> Path | None:
    root = Path(".metaos/planner/batches")
    if not root.exists():
        return None
    candidates = sorted(root.glob("task_batch_*_guarded.json"), key=lambda p: p.stat().st_mtime)
    return candidates[-1] if candidates else None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run one autonomous MetaOS control-loop cycle (planner -> queue -> workers -> supervisor -> metrics)."
    )
    parser.add_argument("--repo", default="")
    parser.add_argument("--max-issues", type=int, default=50)
    parser.add_argument("--per-vertical-cap", type=int, default=12)
    parser.add_argument("--worker-max-jobs", type=int, default=1)
    parser.add_argument("--verticals", default="V:infra,V:backend,V:front,V:agents,V:docs")
    parser.add_argument("--planner-dry-run", action="store_true")
    parser.add_argument("--no-create-issues", action="store_true")
    parser.add_argument("--no-ready", action="store_true")
    parser.add_argument("--allow-high-ready", action="store_true")
    parser.add_argument("--no-worktree", action="store_true")
    parser.add_argument("--worker-dry-run", action="store_true")
    parser.add_argument("--skip-canary", action="store_true")
    parser.add_argument("--skip-evals", action="store_true")
    parser.add_argument("--skip-cost", action="store_true")
    parser.add_argument("--skip-slo", action="store_true")
    parser.add_argument("--auto-improvement-issue", action="store_true", default=True)
    parser.add_argument("--no-auto-improvement-issue", action="store_true")
    parser.add_argument("--allow-failures", action="store_true")
    parser.add_argument("--summary-out", default=".metaos/planner/autonomous_noc_last.json")
    args = parser.parse_args()

    env = resolve_github_context(os.environ.copy())
    if args.repo:
        env["GITHUB_REPOSITORY"] = args.repo

    py = sys.executable or "python3"
    steps: list[dict] = []

    planner_cmd = [
        py,
        "scripts/orchestrator/planner_loop.py",
        "--max-issues",
        str(args.max_issues),
        "--per-vertical-cap",
        str(args.per_vertical_cap),
    ]
    if not args.no_create_issues:
        planner_cmd.append("--create-issues")
    if not args.no_ready:
        planner_cmd.append("--ready")
    if args.planner_dry_run:
        planner_cmd.append("--dry-run")
    if args.allow_high_ready:
        planner_cmd.append("--allow-high-ready")
    if args.repo:
        planner_cmd.extend(["--repo", args.repo])

    try:
        steps.append(run_step("planner_loop", planner_cmd, env, allow_fail=args.allow_failures))
        steps.append(
            run_step(
                "poll_queue",
                [py, "scripts/orchestrator/poll_queue.py"],
                env,
                allow_fail=args.allow_failures,
            )
        )

        verticals = [v.strip() for v in args.verticals.split(",") if v.strip()]
        worker_dry_run = args.worker_dry_run or args.planner_dry_run
        for vertical in verticals:
            worker_cmd = [
                py,
                "scripts/orchestrator/worker_loop.py",
                "--vertical",
                vertical,
                "--once",
                "--max-jobs",
                str(max(1, args.worker_max_jobs)),
            ]
            if args.no_worktree:
                worker_cmd.append("--no-worktree")
            if worker_dry_run:
                worker_cmd.append("--dry-run")
            steps.append(
                run_step(
                    f"worker_{vertical}",
                    worker_cmd,
                    env,
                    allow_fail=True,
                )
            )

        has_repo = bool(env.get("GITHUB_REPOSITORY"))
        has_token = bool(env.get("GITHUB_TOKEN") or env.get("GH_TOKEN"))
        if has_repo and has_token:
            steps.append(
                run_step(
                    "supervisor_sweep",
                    [py, "scripts/orchestrator/supervisor_loop.py", "--mode", "sweep"],
                    env,
                    allow_fail=args.allow_failures,
                )
            )
        else:
            steps.append(
                {
                    "name": "supervisor_sweep",
                    "cmd": [py, "scripts/orchestrator/supervisor_loop.py", "--mode", "sweep"],
                    "exit_code": 0,
                    "elapsed_sec": 0,
                    "ok": True,
                    "skipped": True,
                    "skip_reason": "missing GITHUB_REPOSITORY or GITHUB_TOKEN/GH_TOKEN",
                    "stdout_tail": "",
                    "stderr_tail": "",
                }
            )

        if not args.skip_canary:
            batch = latest_guarded_batch()
            if batch:
                canary_run_path = Path(".metaos/planner/canary/latest_run.json")
                steps.append(
                    run_step(
                        "canary_dispatch",
                        [
                            py,
                            "scripts/orchestrator/canary_dispatch.py",
                            "--batch",
                            str(batch),
                            "--limit",
                            "8",
                            "--simulate",
                            "--output",
                            str(canary_run_path),
                        ],
                        env,
                        allow_fail=True,
                    )
                )
                steps.append(
                    run_step(
                        "canary_score",
                        [
                            py,
                            "scripts/orchestrator/canary_score.py",
                            "--canary-run",
                            str(canary_run_path),
                            "--output",
                            ".metaos/planner/canary/latest_score.json",
                        ],
                        env,
                        allow_fail=True,
                        ok_codes={0, 2},
                    )
                )

        if not args.skip_evals:
            steps.append(
                run_step(
                    "eval_runner",
                    [py, "scripts/orchestrator/eval_runner.py", "--output", "docs/metrics/evals_latest.json"],
                    env,
                    allow_fail=True,
                )
            )

        if not args.skip_cost:
            steps.append(
                run_step(
                    "cost_tracker",
                    [py, "scripts/orchestrator/cost_tracker.py"],
                    env,
                    allow_fail=True,
                )
            )

        if not args.skip_slo:
            env_slo = dict(env)
            env_slo.setdefault("SLO_CHECK_CREATE_ISSUE", "true")
            steps.append(
                run_step(
                    "slo_checker",
                    [py, "scripts/orchestrator/slo_checker.py"],
                    env_slo,
                    allow_fail=True,
                )
            )

        steps.append(
            run_step(
                "campaign_dashboard",
                [py, "scripts/orchestrator/campaign_dashboard.py"],
                env,
                allow_fail=True,
            )
        )
    except RuntimeError as exc:
        summary = {
            "timestamp_utc": utc_now(),
            "status": "failed",
            "error": str(exc),
            "steps": steps,
        }
        out = Path(args.summary_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 1

    failed = [step for step in steps if not step.get("ok")]
    auto_improvement_enabled = args.auto_improvement_issue and not args.no_auto_improvement_issue
    summary = {
        "timestamp_utc": utc_now(),
        "status": "ok" if not failed else "partial",
        "failed_steps": [step["name"] for step in failed],
        "steps": steps,
        "auto_improvement_issue_enabled": auto_improvement_enabled,
    }
    out = Path(args.summary_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if failed and auto_improvement_enabled and (env.get("GITHUB_REPOSITORY")) and (env.get("GITHUB_TOKEN") or env.get("GH_TOKEN")):
        steps.append(
            run_step(
                "auto_improvement_issue",
                [
                    py,
                    "scripts/orchestrator/auto_improvement_issue.py",
                    "--summary",
                    str(out),
                    "--repo",
                    env.get("GITHUB_REPOSITORY", ""),
                ],
                env,
                allow_fail=True,
            )
        )
        failed = [step for step in steps if not step.get("ok")]
        summary["failed_steps"] = [step["name"] for step in failed]
        summary["steps"] = steps
        summary["status"] = "ok" if not failed else "partial"
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
