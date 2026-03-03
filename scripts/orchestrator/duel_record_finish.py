#!/usr/bin/env python3
"""
duel_record_finish.py

Record finish metadata for one benchmark engine.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts.orchestrator.ads_dual_probe import validate_demo_payload
except ImportError:
    from ads_dual_probe import validate_demo_payload


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Record benchmark finish for one engine.")
    parser.add_argument("--engine", required=True, choices=["metaos", "composio"])
    parser.add_argument("--demo-path", required=True)
    parser.add_argument("--pr-url", required=True)
    parser.add_argument("--verify-pass", action="store_true")
    parser.add_argument("--reconciliation-pass", action="store_true")
    parser.add_argument("--reconciliation-source", default="looker")
    parser.add_argument("--reconciliation-note", default="")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    demo_path = Path(args.demo_path)
    if not demo_path.exists():
        print(f"[duel-record] demo not found: {demo_path}")
        return 2
    demo_payload = read_json(demo_path)
    if not validate_demo_payload(demo_payload):
        print(f"[duel-record] invalid demo payload: {demo_path}")
        return 2

    output = (
        Path(args.output)
        if args.output
        else Path(f"benchmarks/ads_dual/output/{args.engine}/finish.json")
    )
    payload = {
        "engine": args.engine,
        "completed_at_utc": iso_utc_now(),
        "verify_pass": bool(args.verify_pass),
        "reconciliation_pass": bool(args.reconciliation_pass),
        "reconciliation_source": args.reconciliation_source,
        "reconciliation_note": args.reconciliation_note,
        "pr_url": args.pr_url,
        "demo_path": str(demo_path),
        "google_ads_ok": bool(demo_payload.get("google_ads_ok")),
        "meta_ads_ok": bool(demo_payload.get("meta_ads_ok")),
    }
    write_json(output, payload)
    print(f"[duel-record] wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
