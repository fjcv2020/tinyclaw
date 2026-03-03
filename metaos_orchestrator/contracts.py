from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
POLICIES_DIR = ROOT / "policies"


def policy_hash() -> str:
    digest = hashlib.sha256()
    for path in sorted(POLICIES_DIR.glob("*")):
        if path.is_file():
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
    return digest.hexdigest()


def normalize_task_card_v2(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out.setdefault("execution_lane", "metaos")
    out.setdefault("verify_profile", "standard")
    out.setdefault("risk", out.get("risk") or "R:med")
    out.setdefault("vertical", out.get("vertical") or "V:infra")
    out.setdefault("policy_hash", policy_hash())
    return out


def queue_job_v2_from_issue(issue_number: int, payload: dict[str, Any]) -> dict[str, Any]:
    card = normalize_task_card_v2(payload)
    stable_key = f"{issue_number}:{card.get('objective', '')}:{card['policy_hash'][:12]}"
    return {
        "schema_version": "2.0",
        "job_id": hashlib.sha1(stable_key.encode("utf-8")).hexdigest()[:16],
        "issue_number": int(issue_number),
        "vertical": card["vertical"],
        "risk": card["risk"],
        "execution_lane": card["execution_lane"],
        "idempotency_key": hashlib.sha1(stable_key.encode("utf-8")).hexdigest(),
        "attempt": 0,
        "policy_hash": card["policy_hash"],
        "verify_profile": card["verify_profile"],
        "status": "planned",
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
