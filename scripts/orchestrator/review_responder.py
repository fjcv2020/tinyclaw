#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request

from telemetry import emit_metric_event
from state_machine import transition_labels


MARKER = "<!-- metaos-review-responder -->"


def detect_repo_from_git() -> str:
    result = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    remote = (result.stdout or "").strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(\.git)?$", remote)
    return match.group(1) if match else ""


def detect_token_from_gh_auth() -> str:
    result = subprocess.run(
        ["gh", "auth", "token"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def gh_request(method: str, repo: str, path: str, token: str, payload: dict | None = None) -> dict:
    url = f"https://api.github.com/repos/{repo}{path}"
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, method=method, data=body)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    with urllib.request.urlopen(req) as response:
        raw = response.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def infer_payload(event_path: str) -> tuple[int | None, int | None, str]:
    try:
        payload = json.loads(open(event_path, "r", encoding="utf-8").read())
    except Exception:
        return None, None, ""

    pr_number = payload.get("pull_request", {}).get("number")
    review = payload.get("review", {})
    review_id = review.get("id")
    state = review.get("state", "")
    return (int(pr_number) if pr_number else None, int(review_id) if review_id else None, state)


def pick_risk(labels: list[dict]) -> str:
    for label in labels:
        name = label.get("name", "")
        if name.startswith("R:"):
            return name
    return "R:med"


def infer_issue_from_pr_body(body: str) -> int | None:
    matches = re.findall(r"(?:Closes|Close|Fixes|Fix)\s+#(\d+)", body or "", flags=re.IGNORECASE)
    if not matches:
        return None
    return int(matches[-1])


def count_rounds(repo: str, pr_number: int, token: str) -> int:
    comments = gh_request("GET", repo, f"/issues/{pr_number}/comments", token)
    if not isinstance(comments, list):
        return 0
    return sum(1 for c in comments if MARKER in c.get("body", ""))


def extract_requested_changes(repo: str, pr_number: int, review_id: int | None, token: str) -> list[str]:
    if not review_id:
        return []
    comments = gh_request("GET", repo, f"/pulls/{pr_number}/reviews/{review_id}/comments", token)
    if not isinstance(comments, list):
        return []

    grouped: dict[str, list[str]] = {}
    for comment in comments[:8]:
        path = comment.get("path", "unknown")
        body = (comment.get("body", "") or "").strip().replace("\n", " ")
        if body:
            grouped.setdefault(path, []).append(body[:220])

    items: list[str] = []
    for path, bodies in grouped.items():
        items.append(f"- `{path}`:")
        for idx, body in enumerate(bodies[:3], start=1):
            items.append(f"  - ({idx}) {body}")
    return items


def set_issue_blocked(repo: str, issue_number: int, token: str, reason: str) -> None:
    issue = gh_request("GET", repo, f"/issues/{issue_number}", token)
    labels = [label.get("name", "") for label in issue.get("labels", [])]
    ok, transitioned, _ = transition_labels(labels, "S:blocked")
    target = transitioned if ok else labels
    if "S:blocked" not in target:
        target.append("S:blocked")
    gh_request("PATCH", repo, f"/issues/{issue_number}", token, payload={"labels": target})
    gh_request(
        "POST",
        repo,
        f"/issues/{issue_number}/comments",
        token,
        payload={"body": f"Review responder escalated to `S:blocked`: {reason}"},
    )


def main() -> int:
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip() or detect_token_from_gh_auth()
    repo = (os.environ.get("GITHUB_REPOSITORY") or "").strip() or detect_repo_from_git()
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    max_rounds = int(os.environ.get("REVIEW_RESPONDER_MAX_ROUNDS", "2"))

    if not token or not repo or not event_path:
        print("missing required env for review responder")
        return 1

    pr_number, review_id, review_state = infer_payload(event_path)
    if not pr_number:
        print("no PR in review event")
        return 0

    if review_state.lower() != "changes_requested":
        print(f"review state={review_state}; nothing to do")
        return 0

    pr = gh_request("GET", repo, f"/pulls/{pr_number}", token)
    labels = pr.get("labels", [])
    risk = pick_risk(labels)
    rounds = count_rounds(repo, pr_number, token)
    linked_issue = infer_issue_from_pr_body(pr.get("body", ""))

    requested_changes = extract_requested_changes(repo, pr_number, review_id, token)
    if not requested_changes:
        requested_changes = ["- Revisa los comentarios de review en la PR y aplica los cambios solicitados."]

    if rounds >= max_rounds:
        body = "\n".join(
            [
                MARKER,
                f"Se alcanzó el máximo de rondas automáticas ({max_rounds}). Escalando a intervención manual.",
                "",
                "Pendientes detectados:",
                *requested_changes,
            ]
        )
        gh_request("POST", repo, f"/issues/{pr_number}/comments", token, payload={"body": body})
        if linked_issue:
            set_issue_blocked(repo, linked_issue, token, "max review responder rounds reached")
        emit_metric_event(
            {
                "event": "review_responder_escalated",
                "issue": linked_issue,
                "pr": pr_number,
                "state_from": "S:in-review",
                "state_to": "S:blocked",
                "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
                "risk": risk,
                "duration_sec": 0,
                "cost_estimate": 0,
                "round": rounds + 1,
            }
        )
        print(json.dumps({"pr": pr_number, "action": "escalated", "round": rounds + 1}))
        return 0

    body = "\n".join(
        [
            MARKER,
            f"Review responder automático (ronda {rounds + 1}/{max_rounds}) detectó `CHANGES_REQUESTED`.",
            "",
            "Checklist de cambios solicitados:",
            *requested_changes,
            "",
            "Siguiente paso sugerido: aplicar cambios, ejecutar `make verify`, y actualizar la PR.",
        ]
    )
    gh_request("POST", repo, f"/issues/{pr_number}/comments", token, payload={"body": body})

    emit_metric_event(
        {
            "event": "review_responder_round",
            "issue": linked_issue,
            "pr": pr_number,
            "state_from": "S:in-review",
            "state_to": "S:in-review",
            "vertical": next((l.get("name") for l in labels if l.get("name", "").startswith("V:")), "V:infra"),
            "risk": risk,
            "duration_sec": 0,
            "cost_estimate": 0,
            "round": rounds + 1,
        }
    )
    print(json.dumps({"pr": pr_number, "action": "responded", "round": rounds + 1}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
