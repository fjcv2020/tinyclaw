#!/usr/bin/env python3
"""
mcp_ads_pro_scoreboard.py

Evaluate MCP Ads Pro contenders from submission JSON files.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable


WEIGHTS = {
    "mcp_google_connector": 10,
    "mcp_meta_connector": 10,
    "unified_skill": 10,
    "query_yesterday_cost": 10,
    "query_campaign_breakdown": 8,
    "query_date_range": 8,
    "error_handling_invalid_token": 8,
    "tests_added": 12,
    "mcp_readme": 8,
    "quality_no_hardcoded_secrets": 16,
}
REQUIRED_TOP_LEVEL = {
    "contender_id",
    "stack",
    "runner",
    "completed_at_utc",
    "pr_url",
    "verify_pass",
    "google_ads_ok",
    "meta_ads_ok",
    "checks",
}
EXPECTED_CONTENDERS = ("metaos_codex", "composio_codex", "metaos_claude", "composio_claude")
EXPECTED_CONTENDER_META = {
    "metaos_codex": ("metaos", "codex"),
    "composio_codex": ("composio", "codex"),
    "metaos_claude": ("metaos", "claude"),
    "composio_claude": ("composio", "claude"),
}
PLACEHOLDER_TOKENS = ("placeholder", "tbd", "example", "your-org", "your-repo")
PR_URL_RE = re.compile(r"^https://github\.com/(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+)/pull/(?P<number>[1-9]\d*)/?$")


def parse_pr_url(url: str) -> tuple[str, str, int] | None:
    match = PR_URL_RE.match(url.strip())
    if not match:
        return None
    return (
        match.group("owner"),
        match.group("repo"),
        int(match.group("number")),
    )


def pr_url_has_placeholder(url: str) -> bool:
    normalized = url.lower()
    return any(token in normalized for token in PLACEHOLDER_TOKENS)


def build_pr_exists_checker() -> Callable[[str], tuple[bool, str | None]]:
    cache: dict[str, tuple[bool, str | None]] = {}

    def pr_exists(pr_url: str) -> tuple[bool, str | None]:
        if pr_url in cache:
            return cache[pr_url]

        parsed = parse_pr_url(pr_url)
        if not parsed:
            result = (False, "pr_url invalid format")
            cache[pr_url] = result
            return result

        owner, repo, number = parsed
        cmd = [
            "gh",
            "pr",
            "view",
            str(number),
            "--repo",
            f"{owner}/{repo}",
            "--json",
            "number,url",
        ]
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
        if proc.returncode != 0:
            result = (False, "pr_url not found in GitHub")
            cache[pr_url] = result
            return result

        try:
            payload = json.loads(proc.stdout or "{}")
            resolved_url = str(payload.get("url", "")).strip()
            if resolved_url and resolved_url.rstrip("/") == pr_url.rstrip("/"):
                result = (True, None)
            else:
                result = (False, "pr_url mismatch with GitHub canonical URL")
        except Exception:  # noqa: BLE001
            result = (False, "could not parse GitHub PR response")
        cache[pr_url] = result
        return result

    return pr_exists


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_submission(
    payload: dict,
    pr_exists_checker: Callable[[str], tuple[bool, str | None]] | None = None,
) -> list[str]:
    errors: list[str] = []
    if not REQUIRED_TOP_LEVEL.issubset(payload.keys()):
        errors.append("missing required top-level fields")
        return errors

    checks = payload.get("checks")
    if not isinstance(checks, dict):
        errors.append("checks must be an object")
        return errors

    missing_checks = [key for key in WEIGHTS if key not in checks]
    if missing_checks:
        errors.append(f"missing checks: {', '.join(missing_checks)}")

    completed = str(payload.get("completed_at_utc", "")).strip()
    try:
        completed_dt = parse_utc(completed)
        if completed_dt > datetime.now(completed_dt.tzinfo):
            errors.append("completed_at_utc cannot be in the future")
    except Exception:  # noqa: BLE001
        errors.append("completed_at_utc invalid")

    contender_id = str(payload.get("contender_id", "")).strip()
    if contender_id not in EXPECTED_CONTENDER_META:
        errors.append("contender_id not in expected benchmark contenders")
    else:
        expected_stack, expected_runner = EXPECTED_CONTENDER_META[contender_id]
        stack = str(payload.get("stack", "")).strip()
        runner = str(payload.get("runner", "")).strip()
        if stack != expected_stack or runner != expected_runner:
            errors.append("stack/runner mismatch for contender_id")

    pr_url = str(payload.get("pr_url", "")).strip()
    if not pr_url:
        errors.append("pr_url missing")
        return errors

    parsed_pr = parse_pr_url(pr_url)
    if not parsed_pr:
        errors.append("pr_url invalid format")
        return errors

    if pr_url_has_placeholder(pr_url):
        errors.append("pr_url placeholder not allowed")
        return errors

    if pr_exists_checker is not None:
        exists, reason = pr_exists_checker(pr_url)
        if not exists:
            errors.append(reason or "pr_url invalid")
    return errors


def compute_score(checks: dict) -> int:
    score = 0
    for key, weight in WEIGHTS.items():
        if bool(checks.get(key)):
            score += weight
    return score


def evaluate_submission(
    payload: dict,
    source_path: Path,
    pr_exists_checker: Callable[[str], tuple[bool, str | None]] | None = None,
) -> dict:
    errors = validate_submission(payload, pr_exists_checker=pr_exists_checker)
    checks = payload.get("checks", {})
    score = compute_score(checks) if isinstance(checks, dict) else 0

    verify_pass = bool(payload.get("verify_pass"))
    google_ok = bool(payload.get("google_ads_ok"))
    meta_ok = bool(payload.get("meta_ads_ok"))
    pr_ok = bool(str(payload.get("pr_url", "")).strip())
    eligible = len(errors) == 0 and verify_pass and google_ok and meta_ok and pr_ok

    completed_at = str(payload.get("completed_at_utc", "")).strip()
    try:
        epoch = int(parse_utc(completed_at).timestamp())
    except Exception:  # noqa: BLE001
        epoch = None

    return {
        "contender_id": payload.get("contender_id", "unknown"),
        "stack": payload.get("stack", "unknown"),
        "runner": payload.get("runner", "unknown"),
        "source_path": str(source_path),
        "eligible": eligible,
        "quality_score": score,
        "verify_pass": verify_pass,
        "google_ads_ok": google_ok,
        "meta_ads_ok": meta_ok,
        "pr_url": payload.get("pr_url", ""),
        "completed_at_utc": completed_at,
        "completed_at_epoch": epoch,
        "errors": errors,
    }


def pick_winner(rows: list[dict]) -> dict | None:
    eligible = [row for row in rows if row["eligible"]]
    if not eligible:
        return None
    return sorted(
        eligible,
        key=lambda row: (-row["quality_score"], row["completed_at_epoch"], row["contender_id"]),
    )[0]


def pick_fallback(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    def key(row: dict) -> tuple:
        epoch = row["completed_at_epoch"] if row["completed_at_epoch"] is not None else 2**63 - 1
        return (-row["quality_score"], epoch, row["contender_id"])
    return sorted(rows, key=key)[0]


def find_missing_contenders(rows: list[dict]) -> list[str]:
    seen = {str(row.get("contender_id", "")).strip() for row in rows}
    return [contender for contender in EXPECTED_CONTENDERS if contender not in seen]


def main() -> int:
    parser = argparse.ArgumentParser(description="Score MCP Ads Pro benchmark contenders.")
    parser.add_argument(
        "--submissions-dir",
        default="benchmarks/mcp_ads_pro/output/submissions",
    )
    parser.add_argument(
        "--output",
        default="benchmarks/mcp_ads_pro/output/scoreboard.json",
    )
    args = parser.parse_args()

    submissions_dir = Path(args.submissions_dir)
    submissions = sorted(submissions_dir.glob("*.json")) if submissions_dir.exists() else []
    rows: list[dict] = []
    pr_exists_checker = build_pr_exists_checker()
    for file_path in submissions:
        payload = read_json(file_path)
        rows.append(evaluate_submission(payload, file_path, pr_exists_checker=pr_exists_checker))

    missing_contenders = find_missing_contenders(rows)
    benchmark_complete = len(missing_contenders) == 0
    winner = pick_winner(rows) if benchmark_complete else None
    provisional_winner = pick_winner(rows) if not benchmark_complete else None
    fallback = pick_fallback(rows) if not winner else None
    out = {
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "expected_contenders": list(EXPECTED_CONTENDERS),
        "is_complete_benchmark": benchmark_complete,
        "missing_contenders": missing_contenders,
        "submissions_count": len(rows),
        "evaluated": rows,
        "winner": winner,
        "provisional_winner": provisional_winner,
        "fallback_winner": fallback,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[mcp-ads-pro-scoreboard] wrote {out_path}")

    if winner:
        print(
            f"[mcp-ads-pro-scoreboard] winner={winner['contender_id']} "
            f"score={winner['quality_score']}"
        )
        return 0
    if provisional_winner:
        print(
            "[mcp-ads-pro-scoreboard] benchmark incomplete; "
            f"provisional_winner={provisional_winner['contender_id']} "
            f"score={provisional_winner['quality_score']}"
        )
    if fallback:
        print(
            f"[mcp-ads-pro-scoreboard] no eligible winner; fallback={fallback['contender_id']} "
            f"score={fallback['quality_score']}"
        )
    else:
        print("[mcp-ads-pro-scoreboard] no submissions found")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
