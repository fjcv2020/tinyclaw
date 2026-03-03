#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
from pathlib import Path

from planner_common import BATCH_ROOT, CANDIDATES_ROOT, load_json, utc_now, write_json, ensure_dirs


def parse_path_locks(path: Path) -> list[str]:
    if not path.exists():
        return []
    lines = path.read_text(encoding='utf-8').splitlines()
    protected: list[str] = []
    in_protected = False
    for raw in lines:
        line = raw.rstrip()
        if line.strip() == 'protected_paths:':
            in_protected = True
            continue
        if in_protected and re.match(r'^\S', line):
            in_protected = False
        if in_protected:
            m = re.match(r'^\s*-\s+(.+?)\s*$', line)
            if m:
                protected.append(m.group(1).strip())
    return protected


def default_test_cmd(vertical: str) -> str:
    return 'make verify' if vertical != 'V:docs' else 'make verify'


def build_ac(title: str) -> list[str]:
    return [
        f"AC1: Implementación completa de '{title}' dentro del scope permitido.",
        'AC2: No modifica rutas fuera de scope ni paths protegidos.',
        'AC3: Verify PASS con evidencia en la PR.',
    ]


def build_dod() -> list[str]:
    return [
        'Verify PASS',
        'Reviewer OK',
        'Checklist completa',
    ]


def render_task_card(item: dict, no_touch_defaults: list[str]) -> str:
    scope_items = item.get('scope', ['scripts/orchestrator/'])
    no_touch = list(dict.fromkeys(no_touch_defaults + ['.metaos/memory/']))
    ac = build_ac(item.get('title', 'Task'))
    dod = build_dod()

    scope_md = '\n'.join(f'- {path}' for path in scope_items)
    no_touch_md = '\n'.join(f'- {path}' for path in no_touch)
    ac_md = '\n'.join(f'- [ ] {entry}' for entry in ac)
    dod_md = '\n'.join(f'- [ ] {entry}' for entry in dod)

    return (
        '## Task Card\n\n'
        f"**Objetivo**: {item.get('objective', item.get('title', ''))}\n\n"
        f"**Vertical**: {item.get('vertical', 'V:agents')}\n\n"
        f"**Riesgo**: {item.get('risk', 'R:med')}\n\n"
        f"**Execution Lane**: {item.get('lane', 'metaos')}\n\n"
        '**Scope permitido**:\n'
        f"{scope_md}\n\n"
        '**NO tocar**:\n'
        f"{no_touch_md}\n\n"
        '**Acceptance Criteria**:\n'
        f"{ac_md}\n\n"
        '**Cómo probar**:\n'
        '```bash\n'
        f"{default_test_cmd(item.get('vertical', 'V:agents'))}\n"
        '```\n\n'
        '**Dependencias**: ninguna\n\n'
        '**Definition of Done**:\n'
        f"{dod_md}\n"
    )


def synthesize(candidates: list[dict], max_issues: int) -> list[dict]:
    no_touch_defaults = parse_path_locks(Path('policies/path_locks.yml'))
    out: list[dict] = []
    for item in candidates[:max_issues]:
        card = render_task_card(item, no_touch_defaults)
        out.append({
            'task_id': item.get('id', ''),
            'candidate_id': item.get('candidate_id', ''),
            'title': f"[{item.get('vertical', 'V:agents')}][{item.get('risk', 'R:med')}] {item.get('title', 'Autonomous task')}",
            'vertical': item.get('vertical', 'V:agents'),
            'risk': item.get('risk', 'R:med'),
            'execution_lane': item.get('lane', 'metaos'),
            'score': item.get('score', 0),
            'source': item.get('source', 'unknown'),
            'scope': item.get('scope', []),
            'no_touch': no_touch_defaults,
            'ac': build_ac(item.get('title', 'Task')),
            'test_cmd': default_test_cmd(item.get('vertical', 'V:agents')),
            'dod': build_dod(),
            'body': card,
        })
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description='Synthesize Task Cards from scored candidates.')
    parser.add_argument('--candidates', default='')
    parser.add_argument('--output', default='')
    parser.add_argument('--max-issues', type=int, default=50)
    args = parser.parse_args()

    ensure_dirs()
    candidates_path = Path(args.candidates) if args.candidates else CANDIDATES_ROOT / f"{utc_now().strftime('%Y-%m-%d')}.json"
    raw = load_json(candidates_path, {})
    if not isinstance(raw, dict):
        print(f"[synthesize-task-cards] invalid candidates file: {candidates_path}")
        return 1
    items = raw.get('items', [])
    if not isinstance(items, list) or not items:
        print(f"[synthesize-task-cards] no candidate items in: {candidates_path}")
        return 1

    batch_items = synthesize(items, args.max_issues)
    payload = {
        'batch_id': f"batch-{utc_now().strftime('%Y%m%d-%H%M%S')}",
        'generated_at_utc': utc_now().isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'source_candidates': str(candidates_path),
        'max_issues': args.max_issues,
        'count': len(batch_items),
        'items': batch_items,
    }
    output = Path(args.output) if args.output else BATCH_ROOT / f"task_batch_{utc_now().strftime('%Y%m%d')}.json"
    write_json(output, payload)
    print(f"[synthesize-task-cards] wrote {output} ({len(batch_items)} tasks)")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
