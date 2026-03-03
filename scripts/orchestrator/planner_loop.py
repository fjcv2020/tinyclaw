#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from planner_common import BATCH_ROOT, utc_now, load_json, write_json, ensure_dirs, run


def apply_guardrails(batch_payload: dict, max_total: int, per_vertical_cap: int, allow_high_ready: bool) -> dict:
    items = batch_payload.get('items', [])
    if not isinstance(items, list):
        return batch_payload

    filtered: list[dict] = []
    vertical_count: Counter[str] = Counter()
    for item in items:
        if len(filtered) >= max_total:
            break
        vertical = str(item.get('vertical', 'V:agents'))
        if vertical_count[vertical] >= per_vertical_cap:
            continue
        if item.get('risk') == 'R:high' and not allow_high_ready:
            item['planner_requires_manual_gate'] = True
        vertical_count[vertical] += 1
        filtered.append(item)

    payload = dict(batch_payload)
    payload['items'] = filtered
    payload['count'] = len(filtered)
    payload['guardrails'] = {
        'max_total': max_total,
        'per_vertical_cap': per_vertical_cap,
        'allow_high_ready': allow_high_ready,
    }
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description='Autonomous planner loop: signals -> candidates -> task batch -> optional issue creation.')
    parser.add_argument('--max-issues', type=int, default=50)
    parser.add_argument('--per-vertical-cap', type=int, default=12)
    parser.add_argument('--create-issues', action='store_true')
    parser.add_argument('--ready', action='store_true')
    parser.add_argument('--allow-high-ready', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--repo', default='')
    args = parser.parse_args()

    ensure_dirs()
    today = utc_now().strftime('%Y-%m-%d')
    compact = utc_now().strftime('%Y%m%d')
    signal_path = Path(f'.metaos/planner/signals/{today}.json')
    candidates_path = Path(f'.metaos/planner/candidates/{today}.json')
    batch_path = BATCH_ROOT / f'task_batch_{compact}.json'
    guarded_batch_path = BATCH_ROOT / f'task_batch_{compact}_guarded.json'

    run(['python3', 'scripts/orchestrator/collect_signals.py', '--output', str(signal_path)])
    run(['python3', 'scripts/orchestrator/score_candidates.py', '--signal', str(signal_path), '--output', str(candidates_path), '--max-candidates', str(args.max_issues)])
    run(['python3', 'scripts/orchestrator/synthesize_task_cards.py', '--candidates', str(candidates_path), '--output', str(batch_path), '--max-issues', str(args.max_issues)])

    batch_payload = load_json(batch_path, {})
    if not isinstance(batch_payload, dict):
        print('[planner-loop] invalid batch output')
        return 1
    guarded = apply_guardrails(
        batch_payload,
        max_total=args.max_issues,
        per_vertical_cap=args.per_vertical_cap,
        allow_high_ready=args.allow_high_ready,
    )
    write_json(guarded_batch_path, guarded)

    issue_summary_path = Path(f'.metaos/planner/issue_seed_{compact}.json')
    if args.create_issues:
        seed_cmd = [
            'python3', 'scripts/orchestrator/seed_batch_tasks.py',
            '--batch', str(guarded_batch_path),
            '--max-create', str(args.max_issues),
            '--output', str(issue_summary_path),
        ]
        if args.repo:
            seed_cmd.extend(['--repo', args.repo])
        if args.ready:
            seed_cmd.append('--ready')
        if args.dry_run:
            seed_cmd.append('--dry-run')
        run(seed_cmd)

    summary = {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'signal_path': str(signal_path),
        'candidates_path': str(candidates_path),
        'batch_path': str(batch_path),
        'guarded_batch_path': str(guarded_batch_path),
        'create_issues': args.create_issues,
        'ready': args.ready,
        'dry_run': args.dry_run,
        'issues_summary_path': str(issue_summary_path) if args.create_issues else '',
        'tasks_count': guarded.get('count', 0),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
