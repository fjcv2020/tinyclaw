#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from planner_common import detect_repo, list_open_issues, list_open_prs, load_jsonl, utc_now


def label_names(item: dict) -> list[str]:
    labels = item.get('labels', [])
    out: list[str] = []
    for label in labels:
        if isinstance(label, dict):
            out.append(str(label.get('name', '')))
    return out


def compute_first_pass_verify_rate(events: list[dict]) -> float:
    dispatches = [e for e in events if e.get('event') == 'dispatch_complete']
    if not dispatches:
        return 0.0
    first = [e for e in dispatches if int(e.get('verify_attempts', 1)) == 1]
    return len(first) / len(dispatches)


def build_dashboard(repo: str) -> dict:
    issues = list_open_issues(repo, limit=500)
    prs = list_open_prs(repo, limit=500)
    events = load_jsonl(Path('docs/metrics/events.jsonl'))

    state_counts = Counter()
    for issue in issues:
        names = label_names(issue)
        state = next((x for x in names if x.startswith('S:')), 'S:unknown')
        state_counts[state] += 1

    merged_events = [e for e in events if e.get('event') in {'auto_merged', 'merged'}]
    retry_events = [e for e in events if e.get('event') in {'supervisor_requeued', 'review_responder_round'}]

    return {
        'issues_created': len([e for e in events if e.get('event') in {'issue_queued', 'task_card_invalid'}]),
        'queued': state_counts.get('S:queued', 0),
        'in_progress': state_counts.get('S:in-progress', 0),
        'prs_open': len(prs),
        'merged': len(merged_events),
        'blocked': state_counts.get('S:blocked', 0),
        'retry_rate': (len(retry_events) / max(len(events), 1)),
        'first_pass_verify_rate': compute_first_pass_verify_rate(events),
        'open_issue_states': dict(state_counts),
    }


def render_markdown(repo: str, kpi: dict) -> str:
    ts = utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z')
    lines = [
        '# Autonomous Campaign Dashboard',
        '',
        f'- Timestamp: `{ts}`',
        f'- Repo: `{repo}`',
        '',
        '## KPIs',
        '',
        f"- issues_created: `{kpi['issues_created']}`",
        f"- queued: `{kpi['queued']}`",
        f"- in_progress: `{kpi['in_progress']}`",
        f"- prs_open: `{kpi['prs_open']}`",
        f"- merged: `{kpi['merged']}`",
        f"- blocked: `{kpi['blocked']}`",
        f"- retry_rate: `{kpi['retry_rate']:.4f}`",
        f"- first_pass_verify_rate: `{kpi['first_pass_verify_rate']:.4f}`",
        '',
        '## Open Issue States',
        '',
    ]
    for state, count in sorted(kpi.get('open_issue_states', {}).items()):
        lines.append(f'- {state}: {count}')
    lines.append('')
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description='Generate autonomous campaign dashboard markdown.')
    parser.add_argument('--repo', default='')
    parser.add_argument('--output', default='')
    args = parser.parse_args()

    repo = args.repo or detect_repo()
    kpi = build_dashboard(repo)
    md = render_markdown(repo, kpi)
    output = Path(args.output) if args.output else Path(f"docs/metrics/autonomous_campaign_{utc_now().strftime('%Y-%m-%d')}.md")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(md, encoding='utf-8')
    print(f"[campaign-dashboard] wrote {output}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
