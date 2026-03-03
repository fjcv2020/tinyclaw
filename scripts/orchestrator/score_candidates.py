#!/usr/bin/env python3
"""
score_candidates.py

Opportunity scoring engine for MetaOS issue prioritization.

Two public APIs:
1. rank_candidates(issues) — scores GitHub issue candidates by composite priority.
2. build_candidates(signal, max_candidates) — scores items from the built-in
   opportunity library using runtime signal data.

Scoring dimensions (weights sum to 1.0):
- risk    (0.35): R:high > R:med > R:low
- state   (0.30): S:ready-for-agent > S:stalled > S:blocked > S:queued > ...
- age     (0.20): older unresolved issue scores higher (capped at AGE_CAP_HOURS)
- vertical(0.15): V:agents > V:infra > V:backend > V:front > V:docs

Usage:
    python3 scripts/orchestrator/score_candidates.py --signal signals/today.json
    python3 scripts/orchestrator/score_candidates.py --max-candidates 10
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Built-in opportunity library
# ---------------------------------------------------------------------------

OPPORTUNITY_LIBRARY: list[dict[str, Any]] = [
    {"id": "T01", "vertical": "V:agents", "risk": "R:med", "title": "Validación estricta Task Card antes de encolar", "scope": ["scripts/orchestrator/poll_queue.py"], "lane": "metaos"},
    {"id": "T02", "vertical": "V:agents", "risk": "R:low", "title": "Tests de regresión para Task Cards incompletas", "scope": ["scripts/orchestrator/test_*"], "lane": "metaos"},
    {"id": "T03", "vertical": "V:agents", "risk": "R:med", "title": "Parser de Task Card robusto", "scope": ["scripts/orchestrator/validate_task_card.py"], "lane": "metaos"},
    {"id": "T04", "vertical": "V:agents", "risk": "R:low", "title": "Errores explicables de validación de contrato", "scope": ["scripts/orchestrator/poll_queue.py"], "lane": "metaos"},
    {"id": "T05", "vertical": "V:agents", "risk": "R:med", "title": "Esquema JSON versionado de payload de cola", "scope": ["scripts/orchestrator/poll_queue.py", "scripts/orchestrator/worker_loop.py"], "lane": "metaos"},
    {"id": "T06", "vertical": "V:agents", "risk": "R:low", "title": "Compatibilidad de payload entre versiones", "scope": ["scripts/orchestrator/test_*"], "lane": "metaos"},
    {"id": "T07", "vertical": "V:agents", "risk": "R:med", "title": "Recuperación de jobs huérfanos en running", "scope": ["scripts/orchestrator/worker_loop.py"], "lane": "metaos"},
    {"id": "T08", "vertical": "V:agents", "risk": "R:low", "title": "Limpieza automática de worktrees stale", "scope": ["scripts/orchestrator/worker_loop.py"], "lane": "metaos"},
    {"id": "T09", "vertical": "V:agents", "risk": "R:med", "title": "Timeout hard en dispatch con policy runtime", "scope": ["scripts/orchestrator/dispatch_worker.py"], "lane": "metaos"},
    {"id": "T10", "vertical": "V:agents", "risk": "R:low", "title": "Catálogo de failure reasons", "scope": ["scripts/orchestrator/worker_loop.py"], "lane": "metaos"},
    {"id": "T11", "vertical": "V:infra", "risk": "R:med", "title": "Healthcheck programado de colas y locks", "scope": ["scripts/orchestrator/queue_health.py"], "lane": "metaos"},
    {"id": "T12", "vertical": "V:infra", "risk": "R:low", "title": "Artifact de estado de colas por ejecución", "scope": [".github/workflows/orchestrator.yml"], "lane": "metaos"},
    {"id": "T13", "vertical": "V:agents", "risk": "R:med", "title": "Control de concurrencia dinámico por vertical", "scope": ["scripts/orchestrator/worker_loop.py", "policies/budget_limits.yml"], "lane": "metaos"},
    {"id": "T14", "vertical": "V:agents", "risk": "R:med", "title": "Lane canary Composio wrapper", "scope": ["scripts/orchestrator/canary_dispatch.py"], "lane": "composio-canary"},
    {"id": "T15", "vertical": "V:agents", "risk": "R:low", "title": "Registro de resultados canary", "scope": [".metaos/planner/canary"], "lane": "composio-canary"},
    {"id": "T16", "vertical": "V:infra", "risk": "R:med", "title": "Colector de señales del sistema", "scope": ["scripts/orchestrator/collect_signals.py"], "lane": "metaos"},
    {"id": "T17", "vertical": "V:infra", "risk": "R:low", "title": "Persistencia diaria de señales", "scope": [".metaos/planner/signals"], "lane": "metaos"},
    {"id": "T18", "vertical": "V:agents", "risk": "R:med", "title": "Motor de scoring de oportunidades", "scope": ["scripts/orchestrator/score_candidates.py"], "lane": "metaos"},
    {"id": "T19", "vertical": "V:agents", "risk": "R:low", "title": "Deduplicación semántica de candidatos", "scope": ["scripts/orchestrator/score_candidates.py"], "lane": "metaos"},
    {"id": "T20", "vertical": "V:agents", "risk": "R:med", "title": "Priorizador por cuotas vertical/riesgo", "scope": ["scripts/orchestrator/score_candidates.py"], "lane": "metaos"},
    {"id": "T21", "vertical": "V:agents", "risk": "R:med", "title": "Generador automático de Task Card", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T22", "vertical": "V:agents", "risk": "R:low", "title": "Estimador de vertical automático", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T23", "vertical": "V:agents", "risk": "R:low", "title": "Estimador de riesgo por heurística", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T24", "vertical": "V:agents", "risk": "R:low", "title": "Constructor de Scope permitido", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T25", "vertical": "V:agents", "risk": "R:low", "title": "Constructor de NO tocar desde path_locks", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T26", "vertical": "V:agents", "risk": "R:med", "title": "Generador de AC medibles", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T27", "vertical": "V:agents", "risk": "R:low", "title": "Generador de Definition of Done", "scope": ["scripts/orchestrator/synthesize_task_cards.py"], "lane": "metaos"},
    {"id": "T28", "vertical": "V:agents", "risk": "R:med", "title": "Seed de issues aprobados en GitHub", "scope": ["scripts/orchestrator/seed_batch_tasks.py"], "lane": "metaos"},
    {"id": "T29", "vertical": "V:agents", "risk": "R:low", "title": "Modo dry-run para seed de issues", "scope": ["scripts/orchestrator/seed_batch_tasks.py"], "lane": "metaos"},
    {"id": "T30", "vertical": "V:agents", "risk": "R:med", "title": "Loop principal del planner autónomo", "scope": ["scripts/orchestrator/planner_loop.py"], "lane": "metaos"},
]

# ---------------------------------------------------------------------------
# Scoring tables
# ---------------------------------------------------------------------------

RISK_WEIGHTS: dict[str, float] = {
    "R:critical": 1.0,
    "R:high": 0.8,
    "R:med": 0.6,
    "R:low": 0.3,
}

STATE_WEIGHTS: dict[str, float] = {
    "S:ready-for-agent": 1.0,
    "S:stalled": 0.9,
    "S:blocked": 0.6,
    "S:queued": 0.4,
    "S:needs-task-card": 0.2,
    "S:in-progress": 0.1,
    "S:in-review": 0.05,
    "S:verify-pass": 0.0,
    "S:merged": 0.0,
}

VERTICAL_WEIGHTS: dict[str, float] = {
    "V:agents": 1.0,
    "V:infra": 0.9,
    "V:backend": 0.8,
    "V:front": 0.7,
    "V:docs": 0.5,
}

# Composite dimension weights (must sum to 1.0)
DIMENSION_WEIGHTS: dict[str, float] = {
    "risk": 0.35,
    "state": 0.30,
    "age": 0.20,
    "vertical": 0.15,
}

# Age scoring: issue age is capped at this many hours; max age score = 1.0
AGE_CAP_HOURS: float = 7 * 24.0  # 7 days

# ---------------------------------------------------------------------------
# Label extraction helpers
# ---------------------------------------------------------------------------


def extract_label_names(issue: dict[str, Any]) -> list[str]:
    """Return a flat list of label name strings from an issue dict."""
    raw = issue.get("labels", [])
    names: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            name = str(item.get("name", "")).strip()
        else:
            name = str(item).strip()
        if name:
            names.append(name)
    return names


def extract_risk(label_names: list[str]) -> str:
    """Return the R:* label present in label_names, defaulting to 'R:low'."""
    for name in label_names:
        if name in RISK_WEIGHTS:
            return name
    for name in label_names:
        if name.startswith("R:"):
            return name
    return "R:low"


def extract_state(label_names: list[str]) -> str | None:
    """Return the S:* state label present in label_names, or None."""
    for name in label_names:
        if name in STATE_WEIGHTS:
            return name
    return None


def extract_vertical(label_names: list[str]) -> str | None:
    """Return the V:* vertical label present in label_names, or None."""
    for name in label_names:
        if name in VERTICAL_WEIGHTS:
            return name
    for name in label_names:
        if name.startswith("V:"):
            return name
    return None


# ---------------------------------------------------------------------------
# Dimension scorers
# ---------------------------------------------------------------------------


def risk_score(risk: str) -> float:
    """Map risk label to [0, 1]."""
    return RISK_WEIGHTS.get(risk, 0.3)


def state_score(state: str | None) -> float:
    """Map state label to [0, 1]. Unknown state treated as mid-priority."""
    if state is None:
        return 0.5
    return STATE_WEIGHTS.get(state, 0.1)


def age_score(created_at: str | None) -> float:
    """
    Compute age score in [0, 1].

    Older issues score higher (starvation prevention), capped at AGE_CAP_HOURS.
    Returns 0.0 on missing or unparseable timestamp.
    """
    if not created_at:
        return 0.0
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        hours_open = max(0.0, (now - created).total_seconds() / 3600.0)
        return min(1.0, hours_open / AGE_CAP_HOURS)
    except (ValueError, TypeError):
        return 0.0


def vertical_score(vertical: str | None) -> float:
    """Map vertical label to [0, 1]. Unknown/missing vertical treated as neutral."""
    if vertical is None:
        return 0.5
    return VERTICAL_WEIGHTS.get(vertical, 0.5)


# ---------------------------------------------------------------------------
# Composite scorer
# ---------------------------------------------------------------------------


def score_candidate(issue: dict[str, Any]) -> dict[str, Any]:
    """
    Compute a composite priority score for a single candidate issue.

    Returns a result dict containing:
    - number, title: issue identifiers
    - risk, state, vertical, created_at: extracted metadata
    - dimensions: per-dimension scores
    - score: composite weighted score in [0, 1]
    """
    label_names = extract_label_names(issue)
    risk = extract_risk(label_names)
    state = extract_state(label_names)
    vertical = extract_vertical(label_names)
    created_at = str(issue.get("created_at", "") or "").strip() or None

    dimensions: dict[str, float] = {
        "risk": risk_score(risk),
        "state": state_score(state),
        "age": age_score(created_at),
        "vertical": vertical_score(vertical),
    }

    composite = sum(DIMENSION_WEIGHTS[dim] * value for dim, value in dimensions.items())
    composite = round(composite, 6)

    return {
        "number": issue.get("number"),
        "title": str(issue.get("title", "")),
        "risk": risk,
        "state": state,
        "vertical": vertical,
        "created_at": created_at,
        "dimensions": dimensions,
        "score": composite,
    }


def rank_candidates(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Score and rank a list of candidate issues.

    Returns the list sorted by descending composite score.
    Ties are broken by issue number (ascending) for determinism.
    Each result has a 'rank' field (1-based).
    """
    scored = [score_candidate(issue) for issue in issues]
    ranked = sorted(scored, key=lambda x: (-x["score"], str(x.get("number") or "")))
    for i, item in enumerate(ranked):
        item["rank"] = i + 1
    return ranked


# ---------------------------------------------------------------------------
# build_candidates  (opportunity-library input API)
# ---------------------------------------------------------------------------


def _slug(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def _score_item(
    item: dict[str, Any],
    signal: dict[str, Any],
    per_vertical_quota: dict[str, int],
    seen_titles: set[str],
) -> float:
    base = 50.0
    risk = item.get("risk", "R:med")
    vertical = item.get("vertical", "V:agents")

    if risk == "R:low":
        base += 12
    elif risk == "R:med":
        base += 6
    else:
        base -= 8

    blocked = int(signal.get("blocked_events", 0))
    stalled = int(signal.get("stalled_events", 0))
    if vertical == "V:agents":
        base += min(20, blocked + stalled)
    if vertical == "V:infra":
        base += min(15, stalled)

    quota = per_vertical_quota.get(vertical, 6)
    base += min(8, quota)

    title = item.get("title", "").strip().lower()
    if title in seen_titles:
        base -= 25

    return round(base, 2)


def _dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = item.get("title", "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def build_candidates(signal: dict[str, Any], max_candidates: int = 50) -> list[dict[str, Any]]:
    """
    Score and rank opportunities from the built-in task library.

    Uses signal data (blocked_events, stalled_events, existing issues) to
    adjust scores.  Returns a deduplicated list capped at max_candidates.

    Parameters
    ----------
    signal:
        Dict with optional keys:
        - issues: list of existing GitHub issue dicts (for dedup by title)
        - blocked_events: int count of recent S:blocked events
        - stalled_events: int count of recent S:stalled events
    max_candidates:
        Maximum number of candidates to return.
    """
    quotas: defaultdict[str, int] = defaultdict(lambda: 6)
    quotas.update({"V:agents": 14, "V:infra": 12, "V:backend": 8, "V:front": 8, "V:docs": 8})

    seen_titles: set[str] = set()
    for issue in signal.get("issues", []):
        title = str(issue.get("title", "")).strip().lower()
        if title:
            seen_titles.add(title)

    ranked: list[dict[str, Any]] = []
    for raw in OPPORTUNITY_LIBRARY:
        item = dict(raw)
        title = item.get("title", "")
        item["candidate_id"] = f"cand-{item.get('id', 'X')}-{_slug(title)}"
        item["source"] = "opportunity_library"
        item["score"] = _score_item(item, signal, quotas, seen_titles)
        item["objective"] = f"Implementar: {title}"
        ranked.append(item)

    ranked.sort(key=lambda x: x.get("score", 0), reverse=True)
    ranked = _dedupe(ranked)
    return ranked[:max_candidates]


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="MetaOS opportunity scoring engine — rank candidates by priority."
    )
    parser.add_argument("--signal", default="", help="Path to signal JSON file.")
    parser.add_argument("--output", default="", help="Path to write ranked candidates JSON.")
    parser.add_argument("--max-candidates", type=int, default=50)
    args = parser.parse_args()

    signal: dict[str, Any] = {}
    if args.signal:
        signal_path = Path(args.signal)
        if not signal_path.exists():
            print(f"[score-candidates] missing signal file: {signal_path}", file=sys.stderr)
            return 1
        try:
            signal = json.loads(signal_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"[score-candidates] ERROR: could not parse signal file: {exc}", file=sys.stderr)
            return 1

    candidates = build_candidates(signal, args.max_candidates)
    payload: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "signal_path": args.signal or "(none)",
        "count": len(candidates),
        "items": candidates,
    }

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[score-candidates] wrote {out_path} ({len(candidates)} candidates)")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
