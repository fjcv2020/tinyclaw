#!/usr/bin/env python3
"""
duel_scoreboard.py

Winner selection for ads-dual benchmark.

Primary winner gate:
- verify PASS
- reconciliation PASS
- demo.json valid with google/meta both OK
- PR URL present

Primary ordering:
- earliest completion time (first valid finish)

Fallback ordering:
- highest weighted score (data_quality, reliability, functional_coverage, delivery_speed)
- then completion checklist score
- then earliest completion
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

try:
    from scripts.orchestrator.ads_dual_probe import validate_demo_payload
except ImportError:
    from ads_dual_probe import validate_demo_payload


def parse_utc(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def delivery_speed_score(epoch: int | None, fastest_valid_epoch: int | None) -> float:
    if epoch is None or fastest_valid_epoch is None or epoch <= 0 or fastest_valid_epoch <= 0:
        return 0.0
    ratio = fastest_valid_epoch / epoch
    return min(1.0, max(0.0, ratio))


def weighted_score(*, data_quality: float, reliability: float, coverage: float, speed: float) -> float:
    return round((0.40 * data_quality) + (0.25 * reliability) + (0.20 * coverage) + (0.15 * speed), 6)


def evaluate_finish(finish: dict, fastest_valid_epoch: int | None = None) -> dict:
    errors: list[str] = []
    demo_path = Path(str(finish.get("demo_path", "")))
    demo_payload: dict = {}

    verify_pass = bool(finish.get("verify_pass"))
    reconciliation_pass = bool(finish.get("reconciliation_pass"))
    if not verify_pass:
        errors.append("verify_pass is false")
    if not reconciliation_pass:
        errors.append("reconciliation_pass is false")

    pr_url = str(finish.get("pr_url", "")).strip()
    if not pr_url:
        errors.append("pr_url missing")

    completed_at_utc = str(finish.get("completed_at_utc", "")).strip()
    try:
        completed_at = parse_utc(completed_at_utc)
    except Exception:  # noqa: BLE001
        completed_at = None
        errors.append("completed_at_utc invalid")

    demo_exists = demo_path.exists()
    if not demo_exists:
        errors.append(f"demo file not found: {demo_path}")
    else:
        demo_payload = read_json(demo_path)
        if not validate_demo_payload(demo_payload):
            errors.append("demo payload shape invalid")
        elif not (demo_payload.get("google_ads_ok") and demo_payload.get("meta_ads_ok")):
            errors.append("demo provider checks are not both true")

    demo_shape_ok = bool(demo_payload) and validate_demo_payload(demo_payload)
    google_ok = bool(demo_payload.get("google_ads_ok")) if demo_payload else False
    meta_ok = bool(demo_payload.get("meta_ads_ok")) if demo_payload else False

    coverage_score = 1.0 if (google_ok and meta_ok) else (0.5 if (google_ok or meta_ok) else 0.0)
    data_quality_score = 1.0 if reconciliation_pass else 0.0
    reliability_score = 1.0 if verify_pass else 0.0
    epoch = int(completed_at.timestamp()) if completed_at else None
    speed_score = delivery_speed_score(epoch, fastest_valid_epoch)

    score = weighted_score(
        data_quality=data_quality_score,
        reliability=reliability_score,
        coverage=coverage_score,
        speed=speed_score,
    )

    completion_score = sum(
        [
            1 if verify_pass else 0,
            1 if reconciliation_pass else 0,
            1 if bool(pr_url) else 0,
            1 if demo_exists else 0,
            1 if demo_shape_ok else 0,
            1 if google_ok else 0,
            1 if meta_ok else 0,
        ]
    )

    return {
        "engine": finish.get("engine", "unknown"),
        "valid": len(errors) == 0,
        "errors": errors,
        "completed_at_utc": completed_at_utc,
        "completed_at_epoch": epoch,
        "verify_pass": verify_pass,
        "reconciliation_pass": reconciliation_pass,
        "reconciliation_source": str(finish.get("reconciliation_source", "")),
        "pr_url": pr_url,
        "demo_path": str(demo_path),
        "demo_exists": demo_exists,
        "demo_shape_ok": demo_shape_ok,
        "demo_google_ok": google_ok,
        "demo_meta_ok": meta_ok,
        "completion_score": completion_score,
        "scores": {
            "data_quality": data_quality_score,
            "reliability": reliability_score,
            "functional_coverage": coverage_score,
            "delivery_speed": speed_score,
            "weighted_total": score,
        },
    }


def _fastest_valid_epoch(finishes: list[dict]) -> int | None:
    epochs: list[int] = []
    for item in finishes:
        if not bool(item.get("verify_pass")):
            continue
        if not bool(item.get("reconciliation_pass")):
            continue
        pr_url = str(item.get("pr_url", "")).strip()
        if not pr_url:
            continue
        try:
            epoch = int(parse_utc(str(item.get("completed_at_utc", ""))).timestamp())
            epochs.append(epoch)
        except Exception:  # noqa: BLE001
            continue
    return min(epochs) if epochs else None


def pick_winner(finishes: list[dict]) -> dict | None:
    fastest_epoch = _fastest_valid_epoch(finishes)
    evaluated = [evaluate_finish(item, fastest_valid_epoch=fastest_epoch) for item in finishes]
    candidates = [item for item in evaluated if item["valid"]]
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: (item["completed_at_epoch"], item["engine"]))[0]


def pick_fallback_winner(finishes: list[dict]) -> dict | None:
    fastest_epoch = _fastest_valid_epoch(finishes)
    evaluated = [evaluate_finish(item, fastest_valid_epoch=fastest_epoch) for item in finishes]
    if not evaluated:
        return None

    def sort_key(item: dict) -> tuple:
        epoch = item["completed_at_epoch"]
        normalized_epoch = epoch if epoch is not None else 2**63 - 1
        return (
            -float(item.get("scores", {}).get("weighted_total", 0.0)),
            -int(item.get("completion_score", 0)),
            normalized_epoch,
            str(item.get("engine", "")),
        )

    return sorted(evaluated, key=sort_key)[0]


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute duel winner for ads dual benchmark.")
    parser.add_argument(
        "--metaos-finish",
        default="benchmarks/ads_dual/output/metaos/finish.json",
    )
    parser.add_argument(
        "--composio-finish",
        default="benchmarks/ads_dual/output/composio/finish.json",
    )
    parser.add_argument(
        "--output",
        default="benchmarks/ads_dual/output/scorecard.json",
    )
    args = parser.parse_args()

    finish_paths = [Path(args.metaos_finish), Path(args.composio_finish)]
    finishes: list[dict] = []
    missing_files: list[str] = []

    for finish_path in finish_paths:
        if not finish_path.exists():
            missing_files.append(str(finish_path))
            continue
        finishes.append(read_json(finish_path))

    fastest_epoch = _fastest_valid_epoch(finishes)
    evaluated = [evaluate_finish(item, fastest_valid_epoch=fastest_epoch) for item in finishes]
    winner = pick_winner(finishes)
    fallback_winner = None if winner else pick_fallback_winner(finishes)
    payload = {
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "missing_finish_files": missing_files,
        "evaluated": evaluated,
        "winner": winner,
        "fallback_winner": fallback_winner,
        "rule": {
            "primary": "first valid finish (verify + reconciliation + demo providers + pr)",
            "fallback": "highest weighted_total, then completion_score, then earliest completion",
        },
    }
    output_path = Path(args.output)
    write_json(output_path, payload)
    print(f"[duel-scoreboard] wrote {output_path}")

    if winner:
        print(
            f"[duel-scoreboard] winner={winner['engine']} completed_at={winner['completed_at_utc']} "
            f"score={winner.get('scores', {}).get('weighted_total')}"
        )
        return 0

    if fallback_winner:
        print(
            "[duel-scoreboard] no valid winner yet; fallback="
            f"{fallback_winner['engine']} score={fallback_winner.get('scores', {}).get('weighted_total')}"
        )
    else:
        print("[duel-scoreboard] no valid winner yet")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
