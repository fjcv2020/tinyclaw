#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from planner_common import CANARY_ROOT, load_json, utc_now, write_json, ensure_dirs


def main() -> int:
    parser = argparse.ArgumentParser(description='Dispatch composio canary subset from task batch.')
    parser.add_argument('--batch', required=True)
    parser.add_argument('--output', default='')
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--simulate', action='store_true', default=False)
    args = parser.parse_args()

    ensure_dirs()
    payload = load_json(Path(args.batch), {})
    if not isinstance(payload, dict):
        print('[canary-dispatch] invalid batch file')
        return 1

    items = payload.get('items', [])
    if not isinstance(items, list):
        items = []

    selected = [i for i in items if i.get('execution_lane') in {'composio-canary', 'dual'}][:args.limit]
    runs: list[dict] = []
    for item in selected:
        runs.append({
            'task_id': item.get('task_id', ''),
            'title': item.get('title', ''),
            'execution_lane': item.get('execution_lane', 'composio-canary'),
            'simulated': bool(args.simulate),
            'status': 'queued',
            'latency_sec': 0,
            'verify_pass': False,
            'review_pass': False,
        })

    result = {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'source_batch': args.batch,
        'selected_count': len(selected),
        'runs': runs,
    }

    output = Path(args.output) if args.output else CANARY_ROOT / f"canary_run_{utc_now().strftime('%Y%m%d-%H%M%S')}.json"
    write_json(output, result)
    print(f"[canary-dispatch] wrote {output} ({len(selected)} canary tasks)")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
