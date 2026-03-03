#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PLANNER_ROOT = Path('.metaos/planner')
CANDIDATES_ROOT = PLANNER_ROOT / 'candidates'
SIGNALS_ROOT = PLANNER_ROOT / 'signals'
BATCH_ROOT = PLANNER_ROOT / 'batches'
CANARY_ROOT = PLANNER_ROOT / 'canary'


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_stamp() -> str:
    return utc_now().strftime('%Y-%m-%d')


def utc_stamp_compact() -> str:
    return utc_now().strftime('%Y%m%d')


def ensure_dirs() -> None:
    for path in (PLANNER_ROOT, CANDIDATES_ROOT, SIGNALS_ROOT, BATCH_ROOT, CANARY_ROOT):
        path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def load_json(path: Path, default: dict | list) -> dict | list:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError:
        return default


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows: list[dict] = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    use_shell = sys.platform == 'win32'
    actual_cmd = ' '.join(cmd) if use_shell else cmd
    return subprocess.run(actual_cmd, check=check, capture_output=capture, text=True, shell=use_shell)


def detect_repo() -> str:
    env = os.environ.get('GITHUB_REPOSITORY')
    if env:
        return env
    result = run(['git', 'remote', 'get-url', 'origin'], capture=True)
    match = re.search(r'github\.com[:/]([^/]+/[^/.]+?)(\.git)?$', result.stdout.strip())
    if match:
        return match.group(1)
    raise RuntimeError('Cannot detect repo. Set GITHUB_REPOSITORY=owner/repo')


def list_open_issues(repo: str, limit: int = 200) -> list[dict]:
    result = run([
        'gh', 'issue', 'list',
        '--repo', repo,
        '--state', 'open',
        '--limit', str(limit),
        '--json', 'number,title,labels,body,createdAt,updatedAt,url',
    ], capture=True)
    payload = json.loads(result.stdout or '[]')
    return payload if isinstance(payload, list) else []


def list_open_prs(repo: str, limit: int = 200) -> list[dict]:
    result = run([
        'gh', 'pr', 'list',
        '--repo', repo,
        '--state', 'open',
        '--limit', str(limit),
        '--json', 'number,title,labels,isDraft,createdAt,updatedAt,url',
    ], capture=True)
    payload = json.loads(result.stdout or '[]')
    return payload if isinstance(payload, list) else []
