#!/usr/bin/env python3
"""
policy_runtime.py

Loads and validates runtime worker policy from policies/budget_limits.yml.
Uses PyYAML when available and falls back to a minimal parser for required keys.
"""
from __future__ import annotations

import re
from pathlib import Path

DEFAULT_MAX_VERIFY_ATTEMPTS = 3
DEFAULT_MAX_WALL_TIME_SECONDS = 1800

REQUIRED_VERTICALS = ["V:front", "V:backend", "V:infra", "V:agents", "V:docs"]
REQUIRED_ROUTE_KEYS = ["agent", "model"]

AGENT_CLI_MAP = {
    "claude_code_cli": "claude",
    "codex_cli": "codex",
    "github_copilot_agent": "codex",
    "claude": "claude",
    "codex": "codex",
}

CODEX_DEFAULT_MODEL = "gpt-5.3-codex"


def _strip_inline_comment(line: str) -> str:
    if "#" not in line:
        return line.rstrip()
    head = line.split("#", 1)[0]
    return head.rstrip()


def _parse_scalar(raw: str) -> str | int | float | bool:
    value = raw.strip().strip('"').strip("'")
    if not value:
        return ""
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    if re.match(r"^-?\d+$", value):
        return int(value)
    if re.match(r"^-?\d+\.\d+$", value):
        return float(value)
    return value


def _manual_parse_budget_limits(text: str) -> dict:
    parsed: dict = {"worker_limits": {"routing": {}}}
    in_worker_limits = False
    in_routing = False
    current_vertical: str | None = None

    for raw_line in text.splitlines():
        line = _strip_inline_comment(raw_line)
        if not line.strip():
            continue

        if re.match(r"^worker_limits:\s*$", line):
            in_worker_limits = True
            in_routing = False
            current_vertical = None
            continue

        if in_worker_limits and re.match(r"^\S", line):
            in_worker_limits = False
            in_routing = False
            current_vertical = None

        if not in_worker_limits:
            continue

        max_verify = re.match(r"^\s{2}max_verify_attempts_per_run:\s*(.+)\s*$", line)
        if max_verify:
            parsed["worker_limits"]["max_verify_attempts_per_run"] = int(_parse_scalar(max_verify.group(1)))
            continue

        max_wall = re.match(r"^\s{2}max_wall_time_seconds:\s*(.+)\s*$", line)
        if max_wall:
            parsed["worker_limits"]["max_wall_time_seconds"] = int(_parse_scalar(max_wall.group(1)))
            continue

        if re.match(r"^\s{2}routing:\s*$", line):
            in_routing = True
            current_vertical = None
            continue

        if not in_routing:
            continue

        vertical = re.match(r"^\s{4}(V:[a-z]+|fallback):\s*$", line)
        if vertical:
            current_vertical = vertical.group(1)
            parsed["worker_limits"]["routing"].setdefault(current_vertical, {})
            continue

        route_kv = re.match(
            r"^\s{6}(agent|model|fallback_agent|fallback_model):\s*(.+?)\s*$",
            line,
        )
        if route_kv and current_vertical:
            key = route_kv.group(1)
            value = str(_parse_scalar(route_kv.group(2)))
            parsed["worker_limits"]["routing"][current_vertical][key] = value

    return parsed


def _load_raw_budget_limits(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(text)
        if isinstance(loaded, dict):
            return loaded
    except Exception:
        pass
    return _manual_parse_budget_limits(text)


def validate_worker_policy(raw: dict) -> tuple[bool, list[str]]:
    issues: list[str] = []
    worker_limits = raw.get("worker_limits")
    if not isinstance(worker_limits, dict):
        return False, ["missing worker_limits mapping"]

    max_verify = worker_limits.get("max_verify_attempts_per_run", DEFAULT_MAX_VERIFY_ATTEMPTS)
    if not isinstance(max_verify, int) or max_verify <= 0:
        issues.append("worker_limits.max_verify_attempts_per_run must be positive integer")

    max_wall = worker_limits.get("max_wall_time_seconds", DEFAULT_MAX_WALL_TIME_SECONDS)
    if not isinstance(max_wall, int) or max_wall <= 0:
        issues.append("worker_limits.max_wall_time_seconds must be positive integer")

    max_jobs = worker_limits.get("max_jobs_per_worker_invocation", 1)
    if not isinstance(max_jobs, int) or max_jobs <= 0:
        issues.append("worker_limits.max_jobs_per_worker_invocation must be positive integer")

    routing = worker_limits.get("routing")
    if not isinstance(routing, dict):
        issues.append("worker_limits.routing must be mapping")
        return False, issues

    for vertical in REQUIRED_VERTICALS:
        route = routing.get(vertical)
        if not isinstance(route, dict):
            issues.append(f"worker_limits.routing.{vertical} missing")
            continue
        for key in REQUIRED_ROUTE_KEYS:
            if not route.get(key):
                issues.append(f"worker_limits.routing.{vertical}.{key} missing")

    return len(issues) == 0, issues


def load_worker_policy(path: str = "policies/budget_limits.yml") -> dict:
    raw = _load_raw_budget_limits(Path(path))
    ok, issues = validate_worker_policy(raw)
    if not ok:
        raise ValueError("; ".join(issues))

    worker_limits = raw["worker_limits"]
    routing = worker_limits.get("routing", {})
    return {
        "max_verify_attempts_per_run": int(
            worker_limits.get("max_verify_attempts_per_run", DEFAULT_MAX_VERIFY_ATTEMPTS)
        ),
        "max_wall_time_seconds": int(
            worker_limits.get("max_wall_time_seconds", DEFAULT_MAX_WALL_TIME_SECONDS)
        ),
        "max_jobs_per_worker_invocation": int(
            worker_limits.get("max_jobs_per_worker_invocation", 1)
        ),
        "routing": routing,
    }


def runtime_route(policy: dict, vertical: str) -> dict:
    routing = policy.get("routing", {})
    route = routing.get(vertical) or routing.get("fallback") or {}
    fallback = routing.get("fallback") or {}
    if not isinstance(route, dict):
        route = {}
    if not isinstance(fallback, dict):
        fallback = {}

    agent_name = str(route.get("agent", fallback.get("agent", "codex_cli")))
    model_name = str(route.get("model", fallback.get("model", "gpt-5.3-codex")))
    fallback_agent_name = str(route.get("fallback_agent", fallback.get("agent", "codex_cli")))
    fallback_model_name = str(route.get("fallback_model", fallback.get("model", "gpt-5.3-codex")))
    runtime_agent = AGENT_CLI_MAP.get(agent_name, "codex")
    runtime_fallback_agent = AGENT_CLI_MAP.get(fallback_agent_name, "codex")

    # "default" is valid for GitHub Copilot agent metadata, but not for direct codex CLI.
    if runtime_agent == "codex" and model_name.strip().lower() in ("", "default"):
        model_name = CODEX_DEFAULT_MODEL
    if runtime_fallback_agent == "codex" and fallback_model_name.strip().lower() in ("", "default"):
        fallback_model_name = CODEX_DEFAULT_MODEL

    return {
        "agent_name": agent_name,
        "model": model_name,
        "fallback_agent_name": fallback_agent_name,
        "fallback_model": fallback_model_name,
        "runtime_agent": runtime_agent,
        "runtime_fallback_agent": runtime_fallback_agent,
    }
