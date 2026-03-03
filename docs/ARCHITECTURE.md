# MetaClawOS Architecture

MetaClawOS is a hybrid autonomous agent platform composed of 3 planes.

## 1. Control Plane (Python / MetaOS)
- Path: `scripts/orchestrator/`, `metaos_orchestrator/`
- Main loop: `discover -> plan -> enqueue -> dispatch -> verify -> review -> merge -> evaluate -> improve`
- Daemon control: `autonomous_noc_control.py`

## 2. Execution Plane (TinyClaw Runtime)
- Path: `src/`, `src/lib/db.ts`, `src/queue-processor.ts`
- Responsibilities:
  - SQLite queue with atomic claims
  - parallel processing by agent
  - dead-letter and stale recovery
  - SSE events for live observability

## 3. Operations Plane (TinyOffice + API)
- Path: `tinyoffice/`, `src/server/routes/control.ts`
- Provides control endpoints and campaign telemetry:
  - `/api/control/campaign/start`
  - `/api/control/campaign/stop`
  - `/api/control/campaign/status`
  - `/api/control/kpis`

## Guardrails
- `No verify, no merge`
- `R:high` requires manual approval
- budget protection at 50/80/100%
- canary promotion only if quality does not regress
