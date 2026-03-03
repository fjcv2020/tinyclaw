#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from planner_common import load_json, load_jsonl, utc_now, write_json


def baseline_success_rate(events: list[dict]) -> float:
    dispatch = [e for e in events if e.get('event') == 'dispatch_complete']
    if not dispatch:
        return 0.0
    success = [e for e in dispatch if int(e.get('verify_attempts', 99)) <= 2]
    return len(success) / len(dispatch)


def canary_success_rate(runs: list[dict]) -> float:
    if not runs:
        return 0.0
    success = [r for r in runs if r.get('verify_pass') and r.get('review_pass')]
    return len(success) / len(runs)


def main() -> int:
    parser = argparse.ArgumentParser(description='Compare MetaOS baseline vs Composio canary and decide promotion.')
    parser.add_argument('--canary-run', required=True)
    parser.add_argument('--events', default='docs/metrics/events.jsonl')
    parser.add_argument('--output', default='')
    parser.add_argument('--min-relative', type=float, default=0.95)
    args = parser.parse_args()

    canary = load_json(Path(args.canary_run), {})
    if not isinstance(canary, dict):
        print('[canary-score] invalid canary run file')
        return 1

    runs = canary.get('runs', [])
    if not isinstance(runs, list):
        runs = []

    events = load_jsonl(Path(args.events))
    base_rate = baseline_success_rate(events)
    canary_rate = canary_success_rate(runs)
    threshold = base_rate * args.min_relative
    promote = canary_rate >= threshold

    result = {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'canary_run': args.canary_run,
        'baseline_success_rate': base_rate,
        'canary_success_rate': canary_rate,
        'min_relative': args.min_relative,
        'threshold': threshold,
        'promote': promote,
    }
    output = Path(args.output) if args.output else Path('.metaos/planner/canary/latest_score.json')
    write_json(output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if promote else 2


if __name__ == '__main__':
    raise SystemExit(main())
