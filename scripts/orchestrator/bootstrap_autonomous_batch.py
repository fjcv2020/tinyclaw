#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from autonomous_task_library import AUTONOMOUS_TASK_LIBRARY
from planner_common import BATCH_ROOT, utc_now, write_json, ensure_dirs
from synthesize_task_cards import synthesize


def main() -> int:
    parser = argparse.ArgumentParser(description='Bootstrap autonomous 50-task batch from built-in roadmap library.')
    parser.add_argument('--output', default='')
    parser.add_argument('--max-issues', type=int, default=50)
    args = parser.parse_args()

    ensure_dirs()
    items = AUTONOMOUS_TASK_LIBRARY[: args.max_issues]
    synthesized = synthesize(items, args.max_issues)
    payload = {
        'batch_id': f"bootstrap-{utc_now().strftime('%Y%m%d-%H%M%S')}",
        'generated_at_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'source': 'autonomous_task_library',
        'max_issues': args.max_issues,
        'count': len(synthesized),
        'items': synthesized,
    }
    output_path = Path(args.output) if args.output else BATCH_ROOT / f"task_batch_{utc_now().strftime('%Y%m%d')}_bootstrap.json"
    write_json(output_path, payload)
    print(f"[bootstrap-autonomous-batch] wrote {output_path} ({len(synthesized)} tasks)")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
