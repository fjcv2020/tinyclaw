#!/usr/bin/env python3
"""
mcp_ads_pro_seed_issues.py

Seed 4 benchmark issues (stack x runner) for MCP Ads Pro.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


STACKS = ("metaos", "composio")
RUNNERS = ("codex", "claude")


def parse_issue_number_from_url(url: str) -> int | None:
    match = re.search(r"/issues/(\d+)$", url.strip())
    return int(match.group(1)) if match else None


def render_issue_body(template: str, contender_id: str, stack: str, runner: str, round_id: str) -> str:
    body = template
    body = body.replace("__CONTENDER_ID__", contender_id)
    body = body.replace("__STACK__", stack)
    body = body.replace("__RUNNER__", runner)
    body = body.replace("__ROUND__", round_id)
    return body


def run(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, text=True, capture_output=capture)


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed MCP Ads Pro benchmark issues.")
    parser.add_argument("--template", default="benchmarks/mcp_ads_pro/task_card_template.md")
    parser.add_argument("--cohort", default="mcp-ads-pro")
    parser.add_argument("--output-dir", default="benchmarks/mcp_ads_pro/output/issue_seed")
    parser.add_argument("--title-prefix", default="[Benchmark MCP Ads Pro]")
    parser.add_argument("--create-gh-issues", action="store_true")
    parser.add_argument("--labels", default="V:agents,R:low,S:ready-for-agent")
    parser.add_argument("--manifest", default="")
    args = parser.parse_args()

    template_path = Path(args.template)
    if not template_path.exists():
        raise RuntimeError(f"template not found: {template_path}")
    template = template_path.read_text(encoding="utf-8")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = [item.strip() for item in args.labels.split(",") if item.strip()]

    manifest = {
        "benchmark": "mcp_ads_pro",
        "cohort": args.cohort,
        "contenders": {},
    }

    for runner in RUNNERS:
        for stack in STACKS:
            contender_id = f"{stack}_{runner}"
            round_id = runner
            body = render_issue_body(template, contender_id, stack, runner, round_id)
            out_path = out_dir / f"{contender_id}.md"
            out_path.write_text(body, encoding="utf-8")

            entry = {
                "contender_id": contender_id,
                "stack": stack,
                "runner": runner,
                "body_path": str(out_path),
                "labels": labels,
            }

            if args.create_gh_issues:
                title = f"{args.title_prefix} {contender_id}"
                cmd = ["gh", "issue", "create", "--title", title, "--body-file", str(out_path)]
                for label in labels:
                    cmd += ["--label", label]
                result = run(cmd, capture=True)
                issue_url = result.stdout.strip().splitlines()[-1].strip()
                entry["issue_url"] = issue_url
                entry["issue_number"] = parse_issue_number_from_url(issue_url)

            manifest["contenders"][contender_id] = entry
            print(f"[mcp-ads-pro-seed] wrote {out_path}")

    manifest_path = Path(args.manifest) if args.manifest else (out_dir / "manifest.json")
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[mcp-ads-pro-seed] wrote manifest {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

