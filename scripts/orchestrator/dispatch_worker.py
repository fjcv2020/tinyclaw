#!/usr/bin/env python3
"""
dispatch_worker.py

Reads a GitHub issue by number, extracts the Task Card, picks the right
worker CLI (claude / codex) based on the vertical declared in the issue,
creates a feature branch + worktree, invokes the worker with full context,
then pushes the branch and opens a Draft PR.

Usage:
    py scripts/orchestrator/dispatch_worker.py <issue_number>

Requirements:
    gh CLI authenticated
    claude / codex CLI installed
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from policy_runtime import load_worker_policy, runtime_route
from state_machine import current_state, transition_labels
from telemetry import emit_metric_event
from validate_task_card import validate_body

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
CODEX_REASONING_EFFORT = "high"

# Cross-platform: powershell on Windows, bash on macOS/Linux
# Use 'powershell' (5.1 inbox) as baseline; pwsh (7) works too but may not be installed
VERIFY_CMD = (
    ["powershell", "-ExecutionPolicy", "Bypass", "-File", "scripts/verify.ps1"]
    if sys.platform == "win32"
    else ["bash", "scripts/verify.sh"]
)

# Cross-platform Python launcher: 'py' on Windows, 'python3' elsewhere
PY = "py" if sys.platform == "win32" else "python3"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run(cmd: list[str], check=True, capture=False, input_text: str | None = None) -> subprocess.CompletedProcess:
    # git and gh are real .exe on Windows; use list args, no shell needed
    return subprocess.run(
        cmd,
        check=check,
        capture_output=capture,
        text=True,
        input=input_text,
    )


def gh(*args, json_out=False) -> dict | str:
    cmd = ["gh"] + list(args)
    if json_out:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return json.loads(result.stdout)
    result = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def detect_repo() -> str:
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    url = run(["git", "remote", "get-url", "origin"], capture=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", url)
    if m:
        return m.group(1)
    raise RuntimeError("Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo")


def extract_vertical(labels: list[dict]) -> str | None:
    for lbl in labels:
        name = lbl.get("name", "")
        if name.startswith("V:"):
            return name
    return None


def extract_risk(labels: list[dict]) -> str:
    for lbl in labels:
        name = lbl.get("name", "")
        if name.startswith("R:"):
            return name
    return "R:low"


def extract_benchmark_type(body: str) -> str | None:
    match = re.search(r"Benchmark Type:\s*`([^`]+)`", body or "", re.IGNORECASE)
    if not match:
        return None
    return match.group(1).strip()


def extract_benchmark_runner(body: str) -> str | None:
    match = re.search(r"Benchmark Runner:\s*`([^`]+)`", body or "", re.IGNORECASE)
    if not match:
        return None
    runner = match.group(1).strip().lower()
    if runner in {"codex", "claude"}:
        return runner
    return None


def maybe_override_agent_for_benchmark(issue_body: str, routed_agent: str, routed_model: str) -> tuple[str, str]:
    benchmark_type = extract_benchmark_type(issue_body)
    requested_runner = extract_benchmark_runner(issue_body)
    if benchmark_type not in {"mcp_ads_pro", "ads_dual"} or not requested_runner:
        return routed_agent, routed_model

    if requested_runner == "codex":
        return "codex", "gpt-5.3-codex"
    return "claude", "claude-sonnet-4-6"


def set_label(repo: str, issue: int, add: list[str], remove: list[str]) -> None:
    for lbl in add:
        gh("issue", "edit", str(issue), "--repo", repo, "--add-label", lbl)
    for lbl in remove:
        gh("issue", "edit", str(issue), "--repo", repo, "--remove-label", lbl)


def clean_runtime_noise() -> None:
    runtime_root = Path(".metaos")
    logs_dir = runtime_root / "logs"
    if logs_dir.exists():
        for log_file in logs_dir.glob("*.log"):
            subprocess.run(["git", "restore", str(log_file)], check=False)

    for temp_file in runtime_root.glob("prompt_*.txt"):
        temp_file.unlink(missing_ok=True)
    for temp_file in runtime_root.glob("codex_out_*.txt"):
        temp_file.unlink(missing_ok=True)


def prepare_isolated_codex_home(target_home: Path) -> None:
    source_home = Path.home() / ".codex"
    target_home.mkdir(parents=True, exist_ok=True)
    if not source_home.exists():
        return

    for item in source_home.iterdir():
        # Isolate state DB per issue to avoid sqlite contention.
        if item.is_file() and item.name.startswith("state_") and item.suffix == ".sqlite":
            continue

        destination = target_home / item.name
        if destination.exists():
            continue
        if item.is_dir():
            shutil.copytree(item, destination, dirs_exist_ok=True)
        else:
            shutil.copy2(item, destination)


def build_worker_prompt(issue: dict, skill_path: Path) -> str:
    skill_text = skill_path.read_text(encoding="utf-8") if skill_path.exists() else ""
    memory_path = Path(".metaos/memory/worker_learnings.md")
    memory_text = memory_path.read_text(encoding="utf-8") if memory_path.exists() else ""
    return f"""
You are a MetaOS worker agent. Follow the skill instructions exactly.

--- SKILL ---
{skill_text}

--- MEMORY (read, do not modify) ---
{memory_text}

--- TASK ---
Issue #{issue['number']}: {issue['title']}

{issue['body']}

--- INSTRUCTIONS ---
1. Summarize the Task Card in 5 bullets before doing anything.
2. Implement ALL Acceptance Criteria.
3. Only touch paths listed in Scope permitido.
4. Never touch paths listed in NO tocar.
5. Never modify `.metaos/memory/*` unless that path is explicitly in Scope permitido.
6. Run `./scripts/verify.ps1` (Windows) or `make verify` (macOS/Linux) after each meaningful change.
7. Final output contract (required):
    - `IMPLEMENTATION_COMPLETE` if code changes were made for this issue.
    - `TASK_ALREADY_DONE` only if you prove (with concrete file evidence) the issue is already implemented.
8. If you cannot complete due tooling/policy limits, output: `IMPLEMENTATION_BLOCKED` and explain why.
9. If unrelated dirty files exist outside scope, ignore them and continue. Do not ask clarification questions.
""".strip()


def issue_label_names(issue: dict) -> list[str]:
    labels = issue.get("labels", [])
    return [label.get("name", "") for label in labels]


def transition_issue_state(repo: str, issue: dict, target: str) -> tuple[bool, str]:
    labels = issue_label_names(issue)
    ok, next_labels, reason = transition_labels(labels, target)
    if not ok:
        return False, reason

    source = current_state(labels)
    if source and source != target:
        gh("issue", "edit", str(issue["number"]), "--repo", repo, "--remove-label", source)
    if target not in labels:
        gh("issue", "edit", str(issue["number"]), "--repo", repo, "--add-label", target)
    issue["labels"] = [{"name": label} for label in next_labels]
    emit_metric_event(
        {
            "event": "state_transition",
            "issue": issue["number"],
            "pr": None,
            "state_from": source,
            "state_to": target,
            "vertical": extract_vertical(issue.get("labels", [])) or "V:infra",
            "risk": extract_risk(issue.get("labels", [])),
            "duration_sec": 0,
            "cost_estimate": 0,
        }
    )
    return True, "ok"


def run_worker_command(cmd_str: str, timeout_seconds: int) -> subprocess.CompletedProcess:
    return subprocess.run(cmd_str, shell=True, text=True, timeout=timeout_seconds)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    if len(sys.argv) < 2:
        print("usage: py scripts/orchestrator/dispatch_worker.py <issue_number>")
        return 2

    issue_number = int(sys.argv[1])
    repo = detect_repo()
    print(f"[dispatch] Repo: {repo} | Issue: #{issue_number}")
    issue_started_at = datetime.now(timezone.utc)

    # 1. Fetch issue
    issue = gh("issue", "view", str(issue_number), "--repo", repo, "--json",
               "number,title,body,labels", json_out=True)
    issue["number"] = int(issue["number"])

    # Runtime policy (source of truth)
    try:
        worker_policy = load_worker_policy()
    except Exception as error:
        set_label(repo, issue_number, add=["S:blocked"], remove=["S:ready-for-agent", "S:queued", "S:in-progress"])
        gh(
            "issue",
            "comment",
            str(issue_number),
            "--repo",
            repo,
            "--body",
            f"Policy runtime invalid: {error}. Marking S:blocked.",
        )
        return 1

    max_verify_attempts = int(worker_policy["max_verify_attempts_per_run"])
    max_wall_time_seconds = int(worker_policy["max_wall_time_seconds"])

    # 2. Validate Task Card
    missing = validate_body(issue.get("body", ""))
    if missing:
        print(f"[dispatch] Task Card incomplete - missing: {missing}")
        set_label(repo, issue_number,
                  add=["S:needs-task-card"], remove=["S:ready-for-agent", "S:queued"])
        gh("issue", "comment", str(issue_number), "--repo", repo,
           "--body", f"Task Card validation failed. Missing fields:\n" +
           "\n".join(f"- {m}" for m in missing))
        return 1

    # 3. Detect vertical & route
    labels = issue.get("labels", [])
    vertical = extract_vertical(labels) or "V:infra"
    risk = extract_risk(labels)
    route = runtime_route(worker_policy, vertical)
    agent = route["runtime_agent"]
    model = route["model"]
    agent, model = maybe_override_agent_for_benchmark(issue.get("body", ""), agent, model)
    skill_file = {
        "V:front":   "skills/metaos-worker-front/SKILL.md",
        "V:agents":  "skills/metaos-worker-front/SKILL.md",
        "V:backend": "skills/metaos-worker-backend/SKILL.md",
        "V:infra":   "skills/metaos-worker-backend/SKILL.md",
        "V:docs":    "skills/metaos-worker-backend/SKILL.md",
    }.get(vertical, "skills/metaos-worker-backend/SKILL.md")

    print(
        f"[dispatch] Vertical={vertical} Risk={risk} Agent={agent} "
        f"model={model} max_verify={max_verify_attempts} timeout={max_wall_time_seconds}s"
    )

    clean_runtime_noise()

    # 4. Create branch
    slug = re.sub(r"[^a-z0-9]+", "-", issue["title"].lower())[:50].strip("-")
    branch = f"feat/{issue_number}-{slug}"
    exists = run(["git", "rev-parse", "--verify", branch], check=False, capture=True)
    if exists.returncode == 0:
        run(["git", "checkout", branch])
    else:
        run(["git", "checkout", "-b", branch])
    print(f"[dispatch] Branch: {branch}")

    # 5. Mark in-progress through state machine
    current = current_state(issue_label_names(issue))
    if current == "S:ready-for-agent":
        moved, reason = transition_issue_state(repo, issue, "S:queued")
        if not moved:
            set_label(repo, issue_number, add=["S:blocked"], remove=["S:ready-for-agent"])
            gh("issue", "comment", str(issue_number), "--repo", repo, "--body", f"State transition rejected: {reason}")
            return 1
    moved, reason = transition_issue_state(repo, issue, "S:in-progress")
    if not moved:
        set_label(repo, issue_number, add=["S:blocked"], remove=["S:queued", "S:ready-for-agent"])
        gh("issue", "comment", str(issue_number), "--repo", repo, "--body", f"State transition rejected: {reason}")
        return 1

    # 6. Build prompt and invoke worker
    metaos_dir = Path(".metaos")
    metaos_dir.mkdir(parents=True, exist_ok=True)
    prompt = build_worker_prompt(issue, Path(skill_file))
    prompt_file = metaos_dir / f"prompt_{issue_number}.txt"
    prompt_file.write_text(prompt, encoding="utf-8")

    print(f"[dispatch] Invoking {agent}...")
    # Use shell file-redirect to avoid stdin/encoding issues with long prompts
    # prompt_file already written above
    cwd = str(Path.cwd()).replace("\\", "/")
    pf = str(prompt_file).replace("\\", "/")
    codex_out = str(metaos_dir / f"codex_out_{issue_number}.txt").replace("\\", "/")
    codex_home_path = metaos_dir / f"codex_home_{issue_number}"
    codex_home_path.mkdir(parents=True, exist_ok=True)
    prepare_isolated_codex_home(codex_home_path)
    codex_home = str(codex_home_path.resolve()).replace("\\", "/")
    if sys.platform == "win32":
        if agent == "claude":
            worker_cmd_str = f'type "{prompt_file}" | claude --allowedTools "Edit,Write,Read,Bash" -p'
        else:
            # This environment enforces read-only unless yolo is explicitly set.
            worker_cmd_str = (
                f'set "CODEX_HOME={codex_home}" && '
                f'type "{prompt_file}" | '
                f'codex exec --dangerously-bypass-approvals-and-sandbox -C "{cwd}" '
                f'-m "{model}" -c model_reasoning_effort="{CODEX_REASONING_EFFORT}" '
                f'-o "{codex_out}" -'
            )
    else:
        if agent == "claude":
            worker_cmd_str = f'claude --allowedTools "Edit,Write,Read,Bash" -p < "{pf}"'
        else:
            worker_cmd_str = (
                f'CODEX_HOME="{codex_home}" '
                f'codex exec --dangerously-bypass-approvals-and-sandbox -C "{cwd}" '
                f'-m "{model}" -c model_reasoning_effort="{CODEX_REASONING_EFFORT}" '
                f'-o "{codex_out}" - < "{pf}"'
            )

    attempts = 0
    while attempts < max_verify_attempts:
        try:
            worker_result = run_worker_command(worker_cmd_str, max_wall_time_seconds)
        except subprocess.TimeoutExpired:
            moved, _ = transition_issue_state(repo, issue, "S:stalled")
            if not moved:
                set_label(repo, issue_number, add=["S:stalled"], remove=["S:in-progress", "S:queued"])
            gh(
                "issue",
                "comment",
                str(issue_number),
                "--repo",
                repo,
                "--body",
                f"Worker timeout after {max_wall_time_seconds}s. Marking S:stalled.",
            )
            print(f"[dispatch] Worker timed out after {max_wall_time_seconds}s.")
            return 124
        if worker_result.returncode != 0:
            moved, _ = transition_issue_state(repo, issue, "S:blocked")
            if not moved:
                set_label(repo, issue_number, add=["S:blocked"], remove=["S:in-progress", "S:queued"])
            gh("issue", "comment", str(issue_number), "--repo", repo,
               "--body", f"Worker command failed with exit code {worker_result.returncode}. "
                         f"Marking S:blocked.")
            print(f"[dispatch] Worker command failed (exit {worker_result.returncode}).")
            return 1
        if agent == "codex":
            codex_last = Path(codex_out)
            if not codex_last.exists():
                moved, _ = transition_issue_state(repo, issue, "S:blocked")
                if not moved:
                    set_label(repo, issue_number, add=["S:blocked"], remove=["S:in-progress", "S:queued"])
                gh("issue", "comment", str(issue_number), "--repo", repo,
                   "--body", "Codex run produced no final output file. Marking S:blocked.")
                print("[dispatch] Missing codex output file.")
                return 1
            final_text = codex_last.read_text(encoding="utf-8", errors="ignore")
            if ("IMPLEMENTATION_COMPLETE" not in final_text
                    and "TASK_ALREADY_DONE" not in final_text):
                moved, _ = transition_issue_state(repo, issue, "S:blocked")
                if not moved:
                    set_label(repo, issue_number, add=["S:blocked"], remove=["S:in-progress", "S:queued"])
                gh("issue", "comment", str(issue_number), "--repo", repo,
                   "--body", "Codex did not return required completion token "
                             "(IMPLEMENTATION_COMPLETE/TASK_ALREADY_DONE). Marking S:blocked.")
                print("[dispatch] Missing completion token in codex output.")
                return 1
        attempts += 1
        print(f"[dispatch] Verify attempt {attempts}/{max_verify_attempts}...")
        verify_cmd = VERIFY_CMD + [vertical]
        result = subprocess.run(verify_cmd, capture_output=False, text=True)
        if result.returncode == 0:
            print("[dispatch] Verify PASS")
            break
        print(f"[dispatch] Verify FAIL (attempt {attempts})")
        if attempts >= max_verify_attempts:
            moved, _ = transition_issue_state(repo, issue, "S:blocked")
            if not moved:
                set_label(repo, issue_number, add=["S:blocked"], remove=["S:in-progress", "S:queued"])
            gh("issue", "comment", str(issue_number), "--repo", repo,
               "--body", f"Worker hit max verify attempts ({max_verify_attempts}). "
                         f"Marking S:blocked. Check workflow logs for verify output.")
            print("[dispatch] Max attempts reached. Issue marked S:blocked.")
            return 1

    # 7. Commit + push + open Draft PR
    run(["git", "add", "-A"])
    subprocess.run(["git", "reset", ".metaos"], check=False)
    diff = subprocess.run(["git", "diff", "--cached", "--name-only"],
                          capture_output=True, text=True).stdout.strip()
    if not diff:
        print("[dispatch] No changes to commit.")
        return 0

    run(["git", "commit", "-m",
         f"feat: {issue['title'].lower()}\n\nCloses #{issue_number}"])
    push_result = subprocess.run(["git", "push", "-u", "origin", branch], check=False)
    if push_result.returncode != 0:
        print("[dispatch] Regular push failed; retrying with --force-with-lease...")
        run(["git", "push", "-u", "origin", branch, "--force-with-lease"])

    pr_body = (
        f"## PR Contract\n\n"
        f"### Linked Issue\nCloses #{issue_number}\n\n"
        f"### Automated worker\nAgent: `{agent}` | Vertical: `{vertical}` | Risk: `{risk}`\n\n"
        f"### Verify\n- [x] `verify` PASS (confirmed before push)\n\n"
        f"### Risk\n`{risk}` / `{vertical}`\n"
    )
    pr_cmd = [
        "gh", "pr", "create", "--repo", repo,
        "--title", f"{issue['title']}",
        "--body", pr_body,
        "--base", "main",
        "--head", branch,
        "--label", vertical,
        "--label", risk,
    ]
    if risk != "R:low":
        pr_cmd.append("--draft")

    pr_create = subprocess.run(pr_cmd, check=False, capture_output=True, text=True)
    if pr_create.returncode != 0:
        existing = gh("pr", "list", "--repo", repo,
                      "--state", "open",
                      "--head", branch,
                      "--json", "number", json_out=True)
        if not existing:
            print(pr_create.stderr.strip())
            moved, _ = transition_issue_state(repo, issue, "S:blocked")
            if not moved:
                set_label(repo, issue_number, add=["S:blocked"], remove=["S:in-progress", "S:queued"])
            gh("issue", "comment", str(issue_number), "--repo", repo,
               "--body", "Failed to create/reuse PR for branch. Marking S:blocked.")
            return 1
        print(f"[dispatch] Reusing existing PR #{existing[0]['number']} for branch {branch}.")

    moved, _ = transition_issue_state(repo, issue, "S:in-review")
    if not moved:
        set_label(repo, issue_number, add=["S:in-review"], remove=["S:in-progress", "S:queued"])
    cycle_time = int((datetime.now(timezone.utc) - issue_started_at).total_seconds())
    emit_metric_event(
        {
            "event": "dispatch_complete",
            "issue": issue_number,
            "pr": None,
            "state_from": "S:in-progress",
            "state_to": "S:in-review",
            "vertical": vertical,
            "risk": risk,
            "duration_sec": cycle_time,
            "cost_estimate": 0,
            "verify_attempts": attempts,
            "worker": f"{agent}:{model}",
        }
    )

    print(f"[dispatch] Draft PR opened. Issue moved to S:in-review.")
    prompt_file.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
