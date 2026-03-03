#!/usr/bin/env python3
"""
state_machine.py

Canonical state labels and transition guards for MetaOS issue lifecycle.
"""
from __future__ import annotations

from typing import Iterable

STATE_LABELS = [
    "S:needs-task-card",
    "S:ready-for-agent",
    "S:queued",
    "S:in-progress",
    "S:in-review",
    "S:verify-pass",
    "S:stalled",
    "S:blocked",
    "S:merged",
]

VALID_TRANSITIONS: dict[str | None, set[str]] = {
    None: {"S:needs-task-card", "S:ready-for-agent"},
    "S:needs-task-card": {"S:ready-for-agent", "S:blocked"},
    "S:ready-for-agent": {"S:queued", "S:blocked"},
    "S:queued": {"S:in-progress", "S:stalled", "S:blocked"},
    "S:in-progress": {"S:in-review", "S:stalled", "S:blocked"},
    "S:in-review": {"S:verify-pass", "S:blocked"},
    "S:verify-pass": {"S:merged", "S:blocked"},
    "S:stalled": {"S:queued", "S:in-progress", "S:blocked"},
    "S:blocked": {"S:ready-for-agent", "S:queued", "S:verify-pass", "S:merged"},
    "S:merged": set(),
}


def current_state(labels: Iterable[str]) -> str | None:
    for label in labels:
        if label in STATE_LABELS:
            return label
    return None


def state_labels(labels: Iterable[str]) -> list[str]:
    return [label for label in labels if label in STATE_LABELS]


def can_transition(source: str | None, target: str) -> bool:
    return target in VALID_TRANSITIONS.get(source, set())


def transition_labels(existing: Iterable[str], target: str) -> tuple[bool, list[str], str]:
    labels = list(existing)
    source = current_state(labels)
    if source == target:
        return True, labels, "no-op"
    if not can_transition(source, target):
        return False, labels, f"invalid transition: {source or 'none'} -> {target}"

    filtered = [label for label in labels if label not in STATE_LABELS]
    filtered.append(target)
    return True, filtered, "ok"
