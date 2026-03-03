#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from planner_common import load_jsonl, utc_now, write_json

MODEL_ESTIMATED_USD_PER_RUN = {
    'gpt-5.3-codex': 0.45,
    'claude-sonnet-4-6': 0.40,
    'default': 0.25,
}


def parse_model(worker_field: str) -> str:
    if ':' in worker_field:
        model = worker_field.split(':', 1)[1].strip()
        return model or 'default'
    return 'default'


def main() -> int:
    parser = argparse.ArgumentParser(description='Estimate operational cost by model and vertical from telemetry events.')
    parser.add_argument('--events', default='docs/metrics/events.jsonl')
    parser.add_argument('--output', default='')
    parser.add_argument('--monthly-cap', type=float, default=50.0)
    args = parser.parse_args()

    events = load_jsonl(Path(args.events))
    dispatches = [e for e in events if e.get('event') == 'dispatch_complete']

    model_totals = defaultdict(float)
    vertical_totals = defaultdict(float)
    total = 0.0
    for event in dispatches:
        worker = str(event.get('worker', ''))
        vertical = str(event.get('vertical', 'V:unknown'))
        model = parse_model(worker)
        run_cost = MODEL_ESTIMATED_USD_PER_RUN.get(model, MODEL_ESTIMATED_USD_PER_RUN['default'])
        model_totals[model] += run_cost
        vertical_totals[vertical] += run_cost
        total += run_cost

    threshold_50 = total >= (args.monthly_cap * 0.5)
    threshold_80 = total >= (args.monthly_cap * 0.8)
    threshold_100 = total >= args.monthly_cap

    payload = {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'dispatch_runs': len(dispatches),
        'estimated_total_usd': round(total, 4),
        'estimated_by_model_usd': {k: round(v, 4) for k, v in sorted(model_totals.items())},
        'estimated_by_vertical_usd': {k: round(v, 4) for k, v in sorted(vertical_totals.items())},
        'monthly_cap_usd': args.monthly_cap,
        'thresholds': {
            '50pct': threshold_50,
            '80pct': threshold_80,
            '100pct': threshold_100,
        },
    }

    output = Path(args.output) if args.output else Path(f"docs/metrics/cost_estimate_{utc_now().strftime('%Y-%m')}.json")
    write_json(output, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
