#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from planner_common import utc_now, write_json
from validate_task_card import validate_body


def evaluate_case(path: Path) -> dict:
    body = path.read_text(encoding='utf-8')
    missing = validate_body(body)
    passed = len(missing) == 0
    return {
        'case': str(path),
        'passed': passed,
        'missing': missing,
        'score': 1.0 if passed else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Run golden task evals for autonomous task-card quality regression.')
    parser.add_argument('--golden-dir', default='tests/evals/tasks')
    parser.add_argument('--output', default='')
    args = parser.parse_args()

    golden_dir = Path(args.golden_dir)
    if not golden_dir.exists():
        print(f'[eval-runner] golden dir missing: {golden_dir}')
        return 0

    cases = sorted(golden_dir.glob('*.md'))
    if not cases:
        print('[eval-runner] no golden cases found')
        return 0

    results = [evaluate_case(path) for path in cases]
    total = len(results)
    passed = sum(1 for row in results if row['passed'])
    score = passed / max(total, 1)

    payload = {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'golden_dir': str(golden_dir),
        'total_cases': total,
        'passed_cases': passed,
        'score': round(score, 4),
        'results': results,
    }
    output = Path(args.output) if args.output else Path('docs/metrics/evals_latest.json')
    write_json(output, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if score >= 0.95 else 2


if __name__ == '__main__':
    raise SystemExit(main())
