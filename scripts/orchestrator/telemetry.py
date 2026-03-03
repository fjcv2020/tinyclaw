#!/usr/bin/env python3
"""
telemetry.py

Minimal runtime telemetry for MetaOS:
- JSONL event stream under docs/metrics/events.jsonl
- Decision log markdown entries under docs/decision_log/YYYY-MM.md
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

METRICS_STREAM = Path("docs/metrics/events.jsonl")
DECISION_LOG_DIR = Path("docs/decision_log")


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def emit_metric_event(event: dict) -> None:
    payload = dict(event)
    payload.setdefault("timestamp", iso_utc_now())
    _ensure_parent(METRICS_STREAM)
    with METRICS_STREAM.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False))
        stream.write("\n")


def append_decision_log(entry: dict) -> Path:
    now = datetime.now(timezone.utc)
    DECISION_LOG_DIR.mkdir(parents=True, exist_ok=True)
    target = DECISION_LOG_DIR / f"{now.strftime('%Y-%m')}.md"

    if not target.exists():
        target.write_text(
            "# MetaOS Decision Log\n\n"
            "Auto-generated merge decisions.\n\n",
            encoding="utf-8",
        )

    lines = [
        f"## {now.strftime('%Y-%m-%d %H:%M:%SZ')} | PR #{entry.get('pr', 'n/a')} | "
        f"{entry.get('vertical', 'n/a')} | {entry.get('risk', 'n/a')}",
        f"- Issue: #{entry.get('issue', 'n/a')}",
        f"- Worker: {entry.get('worker', 'n/a')}",
        f"- Verify attempts: {entry.get('verify_attempts', 'n/a')}",
        f"- Review rounds: {entry.get('review_rounds', 'n/a')}",
        f"- Cycle time (sec): {entry.get('cycle_time_sec', 'n/a')}",
        f"- Estimated cost: {entry.get('cost_estimate', 'n/a')}",
        f"- Merge trigger: {entry.get('merge_trigger', 'n/a')}",
        f"- Outcome: {entry.get('outcome', 'n/a')}",
        "",
    ]
    with target.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines))

    return target
