#!/usr/bin/env python3
"""
supervisor_loop.py

Continuous anti-stall supervisor for MetaOS.

Modes:
- sweep: inspect issue/PR health and apply recovery policy.
- pr-activate: lightweight marker when a PR event arrives.

Policy defaults (overridable by env):
- S:queued stale after 20m  -> requeue + retry marker
- S:in-progress stale after 35m -> requeue + retry marker + engine rotation hint
- S:stalled stale after 45m -> rescue to ready-for-agent (limited rounds)
- PR with pending checks stale after 25m -> comment + optional assignee redirect
- Draft PR with green checks and no CHANGES_REQUESTED -> auto promote to ready-for-review
- Max retries per issue: 2
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

try:
    from scripts.orchestrator.telemetry import emit_metric_event
except ImportError:  # pragma: no cover
    from telemetry import emit_metric_event

STATE_LABELS = {
    "S:needs-task-card",
    "S:ready-for-agent",
    "S:queued",
    "S:in-progress",
    "S:in-review",
    "S:verify-pass",
    "S:stalled",
    "S:blocked",
    "S:merged",
}

SUPERVISOR_LOG = Path("benchmarks/ops/supervisor_log.jsonl")
RETRY_MARKER_RE = re.compile(r"metaos-supervisor-retry:(\d+)")
ENGINE_MARKER_RE = re.compile(r"metaos-supervisor-engine:([a-z0-9_-]+)")
STALLED_RESCUE_MARKER_RE = re.compile(r"metaos-supervisor-stalled-rescue:(\d+)")


@dataclass
class Config:
    repo: str
    token: str
    queued_stale_min: int
    in_progress_stale_min: int
    stalled_stale_min: int
    pr_stale_min: int
    max_retries: int
    max_stalled_rescues: int
    engine_sequence: list[str]
    fallback_assignee: str
    enable_draft_promotion: bool


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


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


def append_supervisor_log(event: dict[str, Any]) -> None:
    payload = dict(event)
    payload.setdefault("timestamp", utc_now().isoformat(timespec="seconds").replace("+00:00", "Z"))
    ensure_parent(SUPERVISOR_LOG)
    with SUPERVISOR_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def gh_request(config: Config, method: str, path: str, payload: dict | None = None) -> dict:
    url = f"https://api.github.com/repos/{config.repo}{path}"
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, method=method, data=body)
    req.add_header("Authorization", f"Bearer {config.token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    with urllib.request.urlopen(req) as response:
        raw = response.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def issue_comments(config: Config, issue_number: int) -> list[dict[str, Any]]:
    data = gh_request(config, "GET", f"/issues/{issue_number}/comments?per_page=100")
    return data if isinstance(data, list) else []


def issue_timeline(config: Config, issue_number: int) -> list[dict[str, Any]]:
    # Timeline includes label change events with timestamps.
    url = f"https://api.github.com/repos/{config.repo}/issues/{issue_number}/timeline?per_page=100"
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization", f"Bearer {config.token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    with urllib.request.urlopen(req) as response:
        raw = response.read().decode("utf-8")
        parsed = json.loads(raw) if raw else []
        return parsed if isinstance(parsed, list) else []


def list_open_issues_with_state(config: Config, state_label: str) -> list[dict[str, Any]]:
    qp = urllib.parse.urlencode({"state": "open", "labels": state_label, "per_page": "100"})
    data = gh_request(config, "GET", f"/issues?{qp}")
    items = data if isinstance(data, list) else []
    # Filter out PR objects; we only want issues here.
    return [item for item in items if isinstance(item, dict) and "pull_request" not in item]


def list_open_prs(config: Config) -> list[dict[str, Any]]:
    data = gh_request(config, "GET", "/pulls?state=open&per_page=100")
    return data if isinstance(data, list) else []


def current_state(labels: list[dict[str, Any]]) -> Optional[str]:
    for item in labels:
        name = str(item.get("name", ""))
        if name in STATE_LABELS:
            return name
    return None


def state_entered_at(config: Config, issue_number: int, state: str, fallback_updated_at: str) -> datetime:
    events = issue_timeline(config, issue_number)
    for event in reversed(events):
        if event.get("event") != "labeled":
            continue
        label = event.get("label") or {}
        if str(label.get("name", "")) != state:
            continue
        created = str(event.get("created_at", "")).strip()
        if created:
            return parse_utc(created)
    return parse_utc(fallback_updated_at)


def set_issue_state(config: Config, issue_number: int, target_state: str) -> None:
    issue = gh_request(config, "GET", f"/issues/{issue_number}")
    labels: list[str] = []
    for item in issue.get("labels", []):
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        if name in STATE_LABELS:
            continue
        labels.append(name)
    labels.append(target_state)
    gh_request(config, "PATCH", f"/issues/{issue_number}", payload={"labels": labels})


def max_retry_count(comments: list[dict[str, Any]]) -> int:
    max_retry = 0
    for comment in comments:
        body = str(comment.get("body", ""))
        for match in RETRY_MARKER_RE.finditer(body):
            try:
                max_retry = max(max_retry, int(match.group(1)))
            except ValueError:
                continue
    return max_retry


def max_stalled_rescue_count(comments: list[dict[str, Any]]) -> int:
    max_round = 0
    for comment in comments:
        body = str(comment.get("body", ""))
        for match in STALLED_RESCUE_MARKER_RE.finditer(body):
            try:
                max_round = max(max_round, int(match.group(1)))
            except ValueError:
                continue
    return max_round


def choose_next_engine(sequence: list[str], current_retry: int) -> str:
    if not sequence:
        return "codex"
    return sequence[current_retry % len(sequence)]


def maybe_set_pr_assignee(config: Config, pr_number: int) -> bool:
    assignee = config.fallback_assignee.strip()
    if not assignee:
        return False
    gh_request(config, "PATCH", f"/issues/{pr_number}", payload={"assignees": [assignee]})
    return True


def recently_marked_pr_stuck(comments: list[dict[str, Any]], window_minutes: int = 60) -> bool:
    cutoff = utc_now() - timedelta(minutes=window_minutes)
    for comment in reversed(comments):
        body = str(comment.get("body", ""))
        if "metaos-supervisor-pr-stuck" not in body:
            continue
        created_at = str(comment.get("created_at", "")).strip()
        if not created_at:
            return True
        if parse_utc(created_at) >= cutoff:
            return True
    return False


def comment_issue(config: Config, issue_number: int, body: str) -> None:
    gh_request(config, "POST", f"/issues/{issue_number}/comments", payload={"body": body})


def pick_risk(labels: list[dict[str, Any]]) -> str:
    for label in labels:
        name = str(label.get("name", ""))
        if name.startswith("R:"):
            return name
    return "R:med"


def infer_issue_from_pr_body(body: str) -> int | None:
    matches = re.findall(r"(?:Closes|Close|Fixes|Fix)\s+#(\d+)", body or "", flags=re.IGNORECASE)
    if not matches:
        return None
    return int(matches[-1])


def checks_are_green(check_runs: list[dict[str, Any]]) -> bool:
    if not check_runs:
        return False
    allowed = {"success", "neutral", "skipped"}
    for run in check_runs:
        if str(run.get("status", "")) != "completed":
            return False
        if str(run.get("conclusion", "")) not in allowed:
            return False
    return True


def has_outstanding_changes_requested(config: Config, pr_number: int) -> bool:
    reviews = gh_request(config, "GET", f"/pulls/{pr_number}/reviews?per_page=100")
    if not isinstance(reviews, list):
        return False
    latest_by_author: dict[str, str] = {}
    for review in reviews:
        user = review.get("user") or {}
        login = str(user.get("login", "")).strip().lower()
        state = str(review.get("state", "")).strip().upper()
        if not login or not state:
            continue
        latest_by_author[login] = state
    return any(state == "CHANGES_REQUESTED" for state in latest_by_author.values())


def mark_pr_ready(config: Config, pr_number: int) -> tuple[bool, str]:
    result = _run_capture(["gh", "pr", "ready", str(pr_number), "--repo", config.repo])
    ok = result.returncode == 0
    output = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
    return ok, output[-500:]


def handle_stalled_issue(config: Config, issue: dict[str, Any], stale_minutes: float) -> None:
    issue_number = int(issue["number"])
    labels = issue.get("labels", [])
    label_names = {str(item.get("name", "")) for item in labels if isinstance(item, dict)}
    if "S:blocked" in label_names:
        return

    comments = issue_comments(config, issue_number)
    rescues = max_stalled_rescue_count(comments)
    if rescues >= config.max_stalled_rescues:
        set_issue_state(config, issue_number, "S:blocked")
        comment_issue(
            config,
            issue_number,
            (
                "<!-- metaos-supervisor-stalled-escalation -->\n"
                "Supervisor: issue `S:stalled` agotó rescates automáticos.\n\n"
                f"- Antigüedad en stalled: `{stale_minutes:.1f}` min\n"
                f"- Rescates aplicados: `{rescues}`\n"
                f"- Límite: `{config.max_stalled_rescues}`\n"
                "Acción: transición a `S:blocked`."
            ),
        )
        emit_metric_event(
            {
                "event": "supervisor_stalled_escalated",
                "issue": issue_number,
                "state_from": "S:stalled",
                "state_to": "S:blocked",
                "duration_sec": int(stale_minutes * 60),
                "retry_count": rescues,
            }
        )
        append_supervisor_log(
            {
                "event": "stalled_escalated",
                "issue": issue_number,
                "stale_minutes": round(stale_minutes, 2),
                "rescues": rescues,
            }
        )
        return

    next_rescue = rescues + 1
    next_retry = max_retry_count(comments) + 1
    next_engine = choose_next_engine(config.engine_sequence, next_retry - 1)
    set_issue_state(config, issue_number, "S:ready-for-agent")
    comment_issue(
        config,
        issue_number,
        (
            f"<!-- metaos-supervisor-stalled-rescue:{next_rescue} -->\n"
            f"<!-- metaos-supervisor-retry:{next_retry} -->\n"
            f"<!-- metaos-supervisor-engine:{next_engine} -->\n"
            "Supervisor: rescate automático de `S:stalled`.\n\n"
            f"- Antigüedad en stalled: `{stale_minutes:.1f}` min\n"
            f"- Rescate: `{next_rescue}/{config.max_stalled_rescues}`\n"
            f"- Reintento global sugerido: `{next_retry}`\n"
            f"- Motor sugerido: `{next_engine}`\n"
            "Acción: transición a `S:ready-for-agent` para nuevo ciclo."
        ),
    )
    emit_metric_event(
        {
            "event": "supervisor_stalled_recovered",
            "issue": issue_number,
            "state_from": "S:stalled",
            "state_to": "S:ready-for-agent",
            "duration_sec": int(stale_minutes * 60),
            "retry_count": next_retry,
            "rescue_round": next_rescue,
            "engine": next_engine,
        }
    )
    append_supervisor_log(
        {
            "event": "stalled_recovered",
            "issue": issue_number,
            "stale_minutes": round(stale_minutes, 2),
            "retry_count": next_retry,
            "rescue_round": next_rescue,
            "engine": next_engine,
        }
    )


def handle_stale_issue(config: Config, issue: dict[str, Any], stale_minutes: float) -> None:
    issue_number = int(issue["number"])
    labels = issue.get("labels", [])
    state = current_state(labels)
    if state not in {"S:queued", "S:in-progress"}:
        return

    comments = issue_comments(config, issue_number)
    retries = max_retry_count(comments)
    if retries >= config.max_retries:
        set_issue_state(config, issue_number, "S:stalled")
        comment_issue(
            config,
            issue_number,
            (
                "<!-- metaos-supervisor-escalation -->\n"
                "Supervisor: agotados reintentos automáticos.\n\n"
                f"- Estado detectado: `{state}`\n"
                f"- Antigüedad: `{stale_minutes:.1f}` min\n"
                f"- Reintentos: `{retries}`\n"
                "Acción: marcado como `S:stalled` y requiere intervención humana."
            ),
        )
        emit_metric_event(
            {
                "event": "supervisor_escalated",
                "issue": issue_number,
                "state_from": state,
                "state_to": "S:stalled",
                "duration_sec": int(stale_minutes * 60),
                "retry_count": retries,
            }
        )
        append_supervisor_log(
            {
                "event": "issue_escalated",
                "issue": issue_number,
                "state": state,
                "stale_minutes": round(stale_minutes, 2),
                "retry_count": retries,
            }
        )
        return

    next_retry = retries + 1
    next_engine = choose_next_engine(config.engine_sequence, retries)
    set_issue_state(config, issue_number, "S:ready-for-agent")
    comment_issue(
        config,
        issue_number,
        (
            f"<!-- metaos-supervisor-retry:{next_retry} -->\n"
            f"<!-- metaos-supervisor-engine:{next_engine} -->\n"
            "Supervisor: detección de bloqueo, se reencola automáticamente.\n\n"
            f"- Estado detectado: `{state}`\n"
            f"- Antigüedad: `{stale_minutes:.1f}` min\n"
            f"- Reintento: `{next_retry}/{config.max_retries}`\n"
            f"- Motor sugerido para siguiente intento: `{next_engine}`\n"
            "Acción: transición a `S:ready-for-agent` para redispatch."
        ),
    )
    emit_metric_event(
        {
            "event": "supervisor_requeued",
            "issue": issue_number,
            "state_from": state,
            "state_to": "S:ready-for-agent",
            "duration_sec": int(stale_minutes * 60),
            "retry_count": next_retry,
            "engine": next_engine,
        }
    )
    append_supervisor_log(
        {
            "event": "issue_requeued",
            "issue": issue_number,
            "state": state,
            "stale_minutes": round(stale_minutes, 2),
            "retry_count": next_retry,
            "engine": next_engine,
        }
    )


def evaluate_issue_states(config: Config) -> None:
    now = utc_now()
    targets = {
        "S:queued": config.queued_stale_min,
        "S:in-progress": config.in_progress_stale_min,
    }
    for state, threshold_min in targets.items():
        issues = list_open_issues_with_state(config, state)
        for issue in issues:
            issue_number = int(issue["number"])
            entered = state_entered_at(config, issue_number, state, str(issue.get("updated_at")))
            stale_minutes = (now - entered).total_seconds() / 60.0
            if stale_minutes >= threshold_min:
                handle_stale_issue(config, issue, stale_minutes)


def evaluate_stalled_issues(config: Config) -> None:
    now = utc_now()
    issues = list_open_issues_with_state(config, "S:stalled")
    for issue in issues:
        issue_number = int(issue["number"])
        entered = state_entered_at(config, issue_number, "S:stalled", str(issue.get("updated_at")))
        stale_minutes = (now - entered).total_seconds() / 60.0
        if stale_minutes < config.stalled_stale_min:
            continue
        handle_stalled_issue(config, issue, stale_minutes)


def last_check_progress_at(check_runs: list[dict[str, Any]], pr_updated_at: str) -> datetime:
    times: list[datetime] = [parse_utc(pr_updated_at)]
    for run in check_runs:
        updated = str(run.get("updated_at", "")).strip()
        if updated:
            times.append(parse_utc(updated))
    return max(times)


def evaluate_pr_stalls(config: Config) -> None:
    now = utc_now()
    prs = list_open_prs(config)
    for pr in prs:
        pr_number = int(pr["number"])
        sha = str((pr.get("head") or {}).get("sha", "")).strip()
        if not sha:
            continue
        checks = gh_request(config, "GET", f"/commits/{sha}/check-runs")
        check_runs = checks.get("check_runs", []) if isinstance(checks, dict) else []

        pending = [run for run in check_runs if str(run.get("status", "")) != "completed"]
        if not pending:
            continue

        last_progress = last_check_progress_at(check_runs, str(pr.get("updated_at")))
        stale_minutes = (now - last_progress).total_seconds() / 60.0
        if stale_minutes < config.pr_stale_min:
            continue

        comments = issue_comments(config, pr_number)
        if recently_marked_pr_stuck(comments):
            continue

        reassigned = maybe_set_pr_assignee(config, pr_number)
        comment_issue(
            config,
            pr_number,
            (
                "<!-- metaos-supervisor-pr-stuck -->\n"
                "Supervisor: PR sin progreso en checks durante ventana de control.\n\n"
                f"- Pending checks: `{len(pending)}`\n"
                f"- Sin progreso durante: `{stale_minutes:.1f}` min\n"
                f"- Reasignación aplicada: `{'sí' if reassigned else 'no'}`\n"
                "Acción recomendada: revisar runner/quota y re-disparar pipeline si procede."
            ),
        )
        emit_metric_event(
            {
                "event": "supervisor_pr_stuck",
                "pr": pr_number,
                "duration_sec": int(stale_minutes * 60),
                "pending_checks": len(pending),
                "reassigned": reassigned,
            }
        )
        append_supervisor_log(
            {
                "event": "pr_stuck",
                "pr": pr_number,
                "stale_minutes": round(stale_minutes, 2),
                "pending_checks": len(pending),
                "reassigned": reassigned,
            }
        )


def evaluate_draft_promotions(config: Config) -> None:
    prs = list_open_prs(config)
    for pr in prs:
        if not bool(pr.get("draft")):
            continue

        pr_number = int(pr["number"])
        labels = pr.get("labels", [])
        risk = pick_risk(labels)
        if risk == "R:high":
            continue

        sha = str((pr.get("head") or {}).get("sha", "")).strip()
        if not sha:
            continue
        checks = gh_request(config, "GET", f"/commits/{sha}/check-runs")
        check_runs = checks.get("check_runs", []) if isinstance(checks, dict) else []
        if not checks_are_green(check_runs):
            continue
        if has_outstanding_changes_requested(config, pr_number):
            continue

        promoted, output = mark_pr_ready(config, pr_number)
        if not promoted:
            append_supervisor_log(
                {
                    "event": "draft_promotion_failed",
                    "pr": pr_number,
                    "error": output,
                }
            )
            continue

        linked_issue = infer_issue_from_pr_body(str(pr.get("body", "")))
        if linked_issue:
            set_issue_state(config, linked_issue, "S:in-review")
        comment_issue(
            config,
            pr_number,
            (
                "<!-- metaos-supervisor-draft-promoted -->\n"
                "Supervisor: PR promovida automáticamente de draft a ready-for-review.\n\n"
                "- Condiciones: checks en verde y sin `CHANGES_REQUESTED` pendientes."
            ),
        )
        emit_metric_event(
            {
                "event": "supervisor_pr_promoted",
                "issue": linked_issue,
                "pr": pr_number,
                "state_from": "S:in-review",
                "state_to": "S:in-review",
                "risk": risk,
                "duration_sec": 0,
                "checks": len(check_runs),
            }
        )
        append_supervisor_log(
            {
                "event": "draft_promoted",
                "pr": pr_number,
                "issue": linked_issue,
                "risk": risk,
                "checks": len(check_runs),
            }
        )


def pr_activate(config: Config, pr_number: int) -> None:
    comments = issue_comments(config, pr_number)
    for comment in reversed(comments):
        body = str(comment.get("body", ""))
        if "metaos-supervisor-pr-activate" not in body:
            continue
        created_at = str(comment.get("created_at", "")).strip()
        if created_at:
            age = utc_now() - parse_utc(created_at)
            if age.total_seconds() < 24 * 60 * 60:
                return
        else:
            return

    comment_issue(
        config,
        pr_number,
        (
            "<!-- metaos-supervisor-pr-activate -->\n"
            "Supervisor activado para esta PR.\n\n"
            "Se monitorizará cada 10 minutos para detectar falta de progreso y bloqueos."
        ),
    )
    emit_metric_event({"event": "supervisor_pr_activated", "pr": pr_number, "duration_sec": 0})
    append_supervisor_log({"event": "pr_activated", "pr": pr_number})


def build_config() -> Config:
    def env_int(name: str, default: int) -> int:
        raw = os.environ.get(name)
        if raw is None:
            return default
        value = str(raw).strip()
        if not value:
            return default
        return int(value)

    def env_bool(name: str, default: bool) -> bool:
        raw = os.environ.get(name)
        if raw is None:
            return default
        value = str(raw).strip().lower()
        if not value:
            return default
        return value in {"1", "true", "yes", "on"}

    repo = os.environ.get("GITHUB_REPOSITORY", "").strip() or detect_repo_from_git()
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip() or detect_token_from_gh_auth()
    if not repo or not token:
        raise RuntimeError("Missing required env vars: GITHUB_REPOSITORY and GITHUB_TOKEN/GH_TOKEN")

    sequence_raw = (os.environ.get("SUPERVISOR_ENGINE_SEQUENCE", "codex,claude,copilot") or "").strip()
    if not sequence_raw:
        sequence_raw = "codex,claude,copilot"
    sequence = [part.strip() for part in sequence_raw.split(",") if part.strip()]

    return Config(
        repo=repo,
        token=token,
        queued_stale_min=env_int("SUPERVISOR_QUEUED_STALE_MIN", 20),
        in_progress_stale_min=env_int("SUPERVISOR_IN_PROGRESS_STALE_MIN", 35),
        stalled_stale_min=env_int("SUPERVISOR_STALLED_STALE_MIN", 45),
        pr_stale_min=env_int("SUPERVISOR_PR_STALE_MIN", 25),
        max_retries=env_int("SUPERVISOR_MAX_RETRIES", 2),
        max_stalled_rescues=env_int("SUPERVISOR_MAX_STALLED_RESCUES", 2),
        engine_sequence=sequence,
        fallback_assignee=(os.environ.get("SUPERVISOR_FALLBACK_ASSIGNEE", "") or "").strip(),
        enable_draft_promotion=env_bool("SUPERVISOR_ENABLE_DRAFT_PROMOTION", True),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="MetaOS continuous supervisor loop")
    parser.add_argument("--mode", choices=["sweep", "pr-activate"], default="sweep")
    parser.add_argument("--pr-number", type=int, default=0)
    args = parser.parse_args()

    config = build_config()

    if args.mode == "pr-activate":
        if args.pr_number <= 0:
            raise RuntimeError("--pr-number is required in pr-activate mode")
        pr_activate(config, args.pr_number)
        return 0

    evaluate_issue_states(config)
    evaluate_stalled_issues(config)
    evaluate_pr_stalls(config)
    if config.enable_draft_promotion:
        evaluate_draft_promotions(config)
    append_supervisor_log({"event": "sweep_completed"})
    print("[supervisor] sweep completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
