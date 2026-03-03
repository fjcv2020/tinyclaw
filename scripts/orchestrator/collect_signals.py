#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from planner_common import SIGNALS_ROOT, detect_repo, list_open_issues, list_open_prs, load_jsonl, utc_now, write_json, ensure_dirs


def label_names(item: dict) -> list[str]:
    labels = item.get('labels', [])
    names: list[str] = []
    for label in labels:
        if isinstance(label, dict):
            names.append(str(label.get('name', '')))
    return names


def build_signal_payload(repo: str) -> dict:
    issues = list_open_issues(repo)
    prs = list_open_prs(repo)
    events = load_jsonl(Path('docs/metrics/events.jsonl'))

    state_counts = Counter()
    risk_counts = Counter()
    vertical_counts = Counter()
    for issue in issues:
        names = label_names(issue)
        state = next((x for x in names if x.startswith('S:')), 'S:unknown')
        risk = next((x for x in names if x.startswith('R:')), 'R:unknown')
        vertical = next((x for x in names if x.startswith('V:')), 'V:unknown')
        state_counts[state] += 1
        risk_counts[risk] += 1
        vertical_counts[vertical] += 1

    failed_checks = [e for e in events if e.get('event') in {'ci_fixer_detected', 'review_responder_escalated'}]
    stalled = [e for e in events if e.get('state_to') == 'S:stalled']
    blocked = [e for e in events if e.get('state_to') == 'S:blocked']

    return {
        'timestamp_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'repo': repo,
        'open_issues': len(issues),
        'open_prs': len(prs),
        'state_counts': dict(state_counts),
        'risk_counts': dict(risk_counts),
        'vertical_counts': dict(vertical_counts),
        'failed_signal_events': len(failed_checks),
        'stalled_events': len(stalled),
        'blocked_events': len(blocked),
        'issues': issues,
        'prs': prs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Collect autonomous planner signals from GitHub and telemetry.')
    parser.add_argument('--repo', default='')
    parser.add_argument('--output', default='')
    args = parser.parse_args()

    ensure_dirs()
    repo = args.repo or detect_repo()
    payload = build_signal_payload(repo)
    output = Path(args.output) if args.output else SIGNALS_ROOT / f"{utc_now().strftime('%Y-%m-%d')}.json"
    write_json(output, payload)
    print(f"[collect-signals] wrote {output}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
