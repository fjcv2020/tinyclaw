#!/usr/bin/env python3
"""
duel_seed_issues.py

Create paired benchmark issue bodies from task card template.
Optionally create GitHub issues using gh CLI.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


ENGINES = ("metaos", "composio")


def render_issue_body(template: str, engine: str, cohort: str) -> str:
    suffix = (
        "\n\n---\n"
        f"Benchmark Engine: `{engine}`\n\n"
        f"Benchmark Cohort: `{cohort}`\n"
    )
    return template.rstrip() + suffix


def run(
    cmd: list[str],
    check: bool = True,
    capture: bool = False,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        check=check,
        text=True,
        capture_output=capture,
    )


def parse_issue_number_from_url(url: str) -> int | None:
    match = re.search(r"/issues/(\d+)$", url.strip())
    return int(match.group(1)) if match else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed paired benchmark issues for ads dual duel.")
    parser.add_argument(
        "--template",
        default="benchmarks/ads_dual/task_card_template.md",
        help="Task card template path.",
    )
    parser.add_argument(
        "--cohort",
        default="exp-ads-dual",
        help="Cohort identifier to include in both issue bodies.",
    )
    parser.add_argument(
        "--title-prefix",
        default="[Benchmark Ads Dual]",
        help="Issue title prefix.",
    )
    parser.add_argument(
        "--output-dir",
        default="benchmarks/ads_dual/output/issue_seed",
        help="Directory where rendered issue markdown files are written.",
    )
    parser.add_argument(
        "--create-gh-issues",
        action="store_true",
        help="Create issues with gh CLI after rendering markdown files.",
    )
    parser.add_argument(
        "--labels",
        default="V:agents,R:low,S:ready-for-agent",
        help="Comma-separated labels applied when creating GH issues.",
    )
    parser.add_argument(
        "--manifest",
        default="",
        help="Manifest JSON path for rendered/created benchmark issues. Defaults to <output-dir>/manifest.json.",
    )
    args = parser.parse_args()

    template_path = Path(args.template)
    if not template_path.exists():
        raise RuntimeError(f"template not found: {template_path}")

    template = template_path.read_text(encoding="utf-8")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    label_list = [item.strip() for item in args.labels.split(",") if item.strip()]
    manifest = {
        "cohort": args.cohort,
        "issues": {},
    }

    for engine in ENGINES:
        body = render_issue_body(template, engine, args.cohort)
        out_path = out_dir / f"{engine}.md"
        out_path.write_text(body, encoding="utf-8")
        print(f"[duel-seed] wrote {out_path}")
        entry = {
            "engine": engine,
            "body_path": str(out_path),
            "labels": label_list,
        }

        if args.create_gh_issues:
            title = f"{args.title_prefix} {engine}"
            cmd = ["gh", "issue", "create", "--title", title, "--body-file", str(out_path)]
            for label in label_list:
                cmd += ["--label", label]
            result = run(cmd, capture=True)
            issue_url = result.stdout.strip().splitlines()[-1].strip()
            issue_number = parse_issue_number_from_url(issue_url)
            entry["issue_url"] = issue_url
            entry["issue_number"] = issue_number
            print(f"[duel-seed] created GH issue for {engine}: {issue_url}")

        manifest["issues"][engine] = entry

    manifest_path = Path(args.manifest) if args.manifest else (out_dir / "manifest.json")
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[duel-seed] wrote manifest {manifest_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
