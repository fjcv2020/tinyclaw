#!/usr/bin/env python3
"""
duel_execute.py

Run benchmark steps for metaos/composio clones:
1) live dual probe
2) verify
3) record finish (if PR URL is available)
4) refresh scoreboard
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=check,
        text=True,
        capture_output=capture,
    )


def default_clone_paths(repo_root: Path) -> dict[str, Path]:
    parent = repo_root.parent
    return {
        "metaos": parent / f"{repo_root.name}_bench_metaos",
        "composio": parent / f"{repo_root.name}_bench_composio",
    }


def build_probe_command(engine: str) -> list[str]:
    return ["python3", "scripts/orchestrator/ads_dual_probe.py", "--engine", engine]


def detect_pr_url(clone_path: Path) -> str:
    branch = run(["git", "branch", "--show-current"], cwd=clone_path, capture=True).stdout.strip()
    if not branch:
        return ""
    result = run(
        [
            "gh",
            "pr",
            "list",
            "--head",
            branch,
            "--state",
            "open",
            "--json",
            "url",
            "--limit",
            "1",
        ],
        cwd=clone_path,
        capture=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    payload = json.loads(result.stdout or "[]")
    if not payload:
        return ""
    return str(payload[0].get("url", "")).strip()


def execute_engine(
    engine: str,
    clone_path: Path,
    output_root: Path,
    skip_verify: bool,
    allow_partial_success: bool,
) -> dict:
    if not clone_path.exists():
        return {"engine": engine, "ok": False, "error": f"clone not found: {clone_path}"}

    probe_cmd = build_probe_command(engine)
    if allow_partial_success:
        probe_cmd.append("--allow-partial-success")
    probe_result = run(probe_cmd, cwd=clone_path, check=False)

    verify_ok = True
    if not skip_verify:
        verify_result = run(["make", "verify"], cwd=clone_path, check=False)
        verify_ok = verify_result.returncode == 0

    clone_demo_path = clone_path / "benchmarks" / "ads_dual" / "output" / engine / "demo.json"
    output_demo_path = output_root / engine / "demo.json"
    if clone_demo_path.exists():
        output_demo_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(clone_demo_path, output_demo_path)

    pr_url = detect_pr_url(clone_path)

    record_ok = False
    if output_demo_path.exists() and pr_url and verify_ok:
        record_cmd = [
            "python3",
            "scripts/orchestrator/duel_record_finish.py",
            "--engine",
            engine,
            "--demo-path",
            str(output_demo_path),
            "--verify-pass",
            "--pr-url",
            pr_url,
            "--output",
            str(output_root / engine / "finish.json"),
        ]
        record_result = run(record_cmd, cwd=clone_path, check=False)
        record_ok = record_result.returncode == 0

    return {
        "engine": engine,
        "ok": probe_result.returncode == 0 and verify_ok,
        "probe_exit_code": probe_result.returncode,
        "verify_pass": verify_ok,
        "demo_path": str(output_demo_path),
        "pr_url": pr_url,
        "finish_recorded": record_ok,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute benchmark duel steps in both clones.")
    parser.add_argument("--source-root", default=".")
    parser.add_argument("--metaos-clone", default="")
    parser.add_argument("--composio-clone", default="")
    parser.add_argument(
        "--engines",
        default="metaos,composio",
        help="Comma-separated engines to run.",
    )
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--allow-partial-success", action="store_true")
    parser.add_argument(
        "--output-root",
        default="benchmarks/ads_dual/output",
        help="Output root for demo and scoreboard files.",
    )
    args = parser.parse_args()

    source_root = Path(args.source_root).resolve()
    defaults = default_clone_paths(source_root)
    clones = {
        "metaos": Path(args.metaos_clone).resolve() if args.metaos_clone else defaults["metaos"],
        "composio": Path(args.composio_clone).resolve() if args.composio_clone else defaults["composio"],
    }
    output_root = (source_root / args.output_root).resolve()

    requested = [item.strip() for item in args.engines.split(",") if item.strip()]
    results = []
    for engine in requested:
        if engine not in clones:
            results.append({"engine": engine, "ok": False, "error": "unknown engine"})
            continue
        result = execute_engine(
            engine=engine,
            clone_path=clones[engine],
            output_root=output_root,
            skip_verify=args.skip_verify,
            allow_partial_success=args.allow_partial_success,
        )
        results.append(result)
        print(f"[duel-execute] {engine}: {result}")

    scoreboard_cmd = ["python3", "scripts/orchestrator/duel_scoreboard.py"]
    scoreboard_result = run(scoreboard_cmd, cwd=source_root, check=False)
    print(f"[duel-execute] scoreboard exit={scoreboard_result.returncode}")

    all_ok = all(item.get("ok") for item in results if "ok" in item)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
