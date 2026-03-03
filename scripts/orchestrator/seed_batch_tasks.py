#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from planner_common import detect_repo, list_open_issues, load_json, run, utc_now


def label_names(item: dict) -> list[str]:
    labels = item.get('labels', [])
    names: list[str] = []
    for label in labels:
        if isinstance(label, dict):
            names.append(str(label.get('name', '')))
    return names


def open_titles(repo: str) -> set[str]:
    issues = list_open_issues(repo, limit=500)
    return {str(issue.get('title', '')).strip().lower() for issue in issues}


def create_issue(repo: str, task: dict, ready: bool) -> int:
    labels = [task.get('vertical', 'V:agents'), task.get('risk', 'R:med')]
    if ready and task.get('risk') != 'R:high':
        labels.append('S:ready-for-agent')
    else:
        labels.append('S:needs-task-card')

    cmd = [
        'gh', 'issue', 'create',
        '--repo', repo,
        '--title', str(task.get('title', 'Autonomous task')),
        '--body', str(task.get('body', '')),
    ]
    for label in labels:
        cmd.extend(['--label', label])
    result = run(cmd, capture=True)
    out = (result.stdout or '').strip()
    if out.rsplit('/', 1)[-1].isdigit():
        return int(out.rsplit('/', 1)[-1])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='Create GitHub issues from autonomous task batch manifest.')
    parser.add_argument('--batch', required=True)
    parser.add_argument('--repo', default='')
    parser.add_argument('--max-create', type=int, default=50)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--ready', action='store_true', help='When set, non-R:high tasks are created directly as S:ready-for-agent')
    parser.add_argument('--output', default='')
    args = parser.parse_args()

    repo = args.repo or detect_repo()
    payload = load_json(Path(args.batch), {})
    if not isinstance(payload, dict):
        print('[seed-batch] invalid batch payload')
        return 1

    items = payload.get('items', [])
    if not isinstance(items, list) or not items:
        print('[seed-batch] no items in batch')
        return 1

    existing_titles = open_titles(repo)
    created: list[dict] = []
    skipped: list[dict] = []

    for task in items:
        if len(created) >= args.max_create:
            break
        title = str(task.get('title', '')).strip()
        if not title:
            continue
        if title.lower() in existing_titles:
            skipped.append({'title': title, 'reason': 'duplicate-open-title'})
            continue

        if args.dry_run:
            created.append({'title': title, 'issue_number': 0, 'mode': 'dry-run'})
            existing_titles.add(title.lower())
            continue

        issue_number = create_issue(repo, task, ready=args.ready)
        created.append({'title': title, 'issue_number': issue_number, 'mode': 'created'})
        existing_titles.add(title.lower())

    summary = {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'repo': repo,
        'batch': args.batch,
        'max_create': args.max_create,
        'dry_run': args.dry_run,
        'ready': args.ready,
        'created_count': len(created),
        'skipped_count': len(skipped),
        'created': created,
        'skipped': skipped,
    }
    if args.output:
        Path(args.output).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
