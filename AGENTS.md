# AGENTS.md — MetaClawOS Canonical Context

## Mission
MetaClawOS is a full autonomous agent platform that merges:
- TinyClaw runtime reliability (SQLite queue, lanes, dead-letter, multichannel)
- MetaOS governance and autonomous PR factory loop (`No verify, no merge`)

## Architecture Planes
1. Control Plane (Python): `scripts/orchestrator/`, `metaos_orchestrator/`
2. Execution Plane (TypeScript): `src/`, `src/lib/db.ts`, `src/queue-processor.ts`
3. Operations Plane (API + TinyOffice): `src/server/`, `tinyoffice/`

## Non-Negotiable Rules
- `R:high` requires manual approval for execution and merge.
- Verification gate is mandatory before merge.
- Policy deny-first; no bypass of path/risk locks.
- Budget and retry guardrails must remain active in autonomous mode.

## Contracts
- Task Card V2 schema: `schemas/task_card_v2.json`
- Queue Job V2 schema: `schemas/queue_job_v2.json`

## Local state
- `.metaclaw/` and `.metaos/` are runtime state directories.
- Runtime metrics and queue events are operational artifacts, not source of truth.

## Entry Points
- CLI: `./bin/metaclaw`
- API control endpoints: `/api/control/*`
- Daemon control: `scripts/orchestrator/autonomous_noc_control.py`

## Success definition
A task is complete only if:
1. Acceptance criteria are met
2. Verify passes
3. Review policy is satisfied
4. Merge policy is satisfied
