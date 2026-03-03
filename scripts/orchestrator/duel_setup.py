#!/usr/bin/env python3
"""
duel_setup.py

Prepare two isolated benchmark clones from the same commit base:
- ../MetaOS_bench_metaos
- ../MetaOS_bench_composio

Each clone receives its own branch:
- bench/metaos-ads-dual-<timestamp>
- bench/composio-ads-dual-<timestamp>
"""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ENGINES = ("metaos", "composio")


def run(cmd: list[str], cwd: Path | None = None, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=check,
        capture_output=capture,
        text=True,
    )


def build_branch_name(engine: str, stamp: datetime) -> str:
    return f"bench/{engine}-ads-dual-{stamp.strftime('%Y%m%d-%H%M%S')}"


def build_clone_paths(repo_root: Path, destination_parent: Path) -> dict[str, Path]:
    return {
        "metaos": destination_parent / f"{repo_root.name}_bench_metaos",
        "composio": destination_parent / f"{repo_root.name}_bench_composio",
    }


def parse_stamp(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = datetime.strptime(value, "%Y%m%d-%H%M%S")
    return parsed.replace(tzinfo=timezone.utc)


def clone_repo(source: Path, destination: Path, reuse_existing: bool) -> None:
    if destination.exists():
        if not reuse_existing:
            raise RuntimeError(
                f"destination exists: {destination}. Use --reuse-existing to keep it."
            )
        return
    run(["git", "clone", str(source), str(destination)])


def checkout_branch(clone_path: Path, branch: str) -> None:
    existing = run(["git", "branch", "--list", branch], cwd=clone_path, capture=True).stdout.strip()
    if existing:
        run(["git", "checkout", branch], cwd=clone_path)
        return
    run(["git", "checkout", "-b", branch], cwd=clone_path)


def write_manifest(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare benchmark clones for MetaOS vs Composio.")
    parser.add_argument("--source-root", default=".", help="Source repository root.")
    parser.add_argument(
        "--destination-parent",
        default="..",
        help="Parent directory where benchmark clones are created.",
    )
    parser.add_argument(
        "--timestamp",
        default="",
        help="UTC timestamp for branch names (format YYYYMMDD-HHMMSS).",
    )
    parser.add_argument(
        "--reuse-existing",
        action="store_true",
        help="Reuse existing clone directories instead of failing.",
    )
    parser.add_argument(
        "--manifest",
        default="benchmarks/ads_dual/output/setup_manifest.json",
        help="Manifest path written in source repo.",
    )
    args = parser.parse_args()

    source_root = Path(args.source_root).resolve()
    destination_parent = Path(args.destination_parent).resolve()
    if not (source_root / ".git").exists():
        raise RuntimeError(f"not a git repository: {source_root}")

    stamp = parse_stamp(args.timestamp)
    clones = build_clone_paths(source_root, destination_parent)
    result = {
        "prepared_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_root": str(source_root),
        "destination_parent": str(destination_parent),
        "clones": {},
    }

    for engine in ENGINES:
        clone_path = clones[engine]
        branch = build_branch_name(engine, stamp)
        clone_repo(source_root, clone_path, args.reuse_existing)
        checkout_branch(clone_path, branch)
        result["clones"][engine] = {
            "path": str(clone_path),
            "branch": branch,
        }
        print(f"[duel-setup] {engine}: {clone_path} ({branch})")

    manifest_path = (source_root / args.manifest).resolve()
    write_manifest(manifest_path, result)
    print(f"[duel-setup] manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
