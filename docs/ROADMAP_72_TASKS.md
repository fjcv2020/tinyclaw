# MetaClawOS 72-Task Execution Roadmap

Date: 2026-03-03
Owner: MetaClawOS control-plane
Goal: run autonomous operation for 72h with strict guardrails.

## Status Legend
- `DONE`: implemented and verified in this repo.
- `PARTIAL`: scaffolded, needs hardening/integration.
- `TODO`: not implemented yet.

## Fase 0 — Bootstrap y fork (T01-T12)
1. T01 `TODO` Create GitHub fork (remote origin still pending).
2. T02 `DONE` Create local project at `/Users/trabajo/Desktop/MetaClawOS`.
3. T03 `PARTIAL` Configure remotes (`upstream` configured, `origin` pending fork URL).
4. T04 `DONE` Create branch `codex/metaclaw-bootstrap`.
5. T05 `DONE` Import `metaos_orchestrator/` and orchestrator scripts.
6. T06 `DONE` Copy baseline policies from MetaOS.
7. T07 `DONE` Add MetaClawOS `AGENTS.md`.
8. T08 `DONE` Add `docs/ARCHITECTURE.md`.
9. T09 `DONE` Add `docs/RUNBOOK_72H.md`.
10. T10 `DONE` Hybrid verify pipeline in repo (`make verify` + Node build).
11. T11 `DONE` Add autonomous NOC workflow/scripting baseline.
12. T12 `DONE` Baseline verification passes (`npm run build`, `make verify`).

## Fase 1 — Contratos y modelos (T13-T24)
13. T13 `DONE` Task Card V2 template applied.
14. T14 `DONE` `schemas/task_card_v2.json`.
15. T15 `DONE` `schemas/queue_job_v2.json`.
16. T16 `PARTIAL` V1->V2 compatibility logic exists in orchestrator/contracts.
17. T17 `PARTIAL` Policy hash supported in queue/control records.
18. T18 `DONE` `execution_lane` required (`metaos|tinyclaw|dual|canary`).
19. T19 `DONE` `verify_profile` persisted.
20. T20 `DONE` SQLite table `jobs_control`.
21. T21 `DONE` SQLite table `campaign_runs`.
22. T22 `DONE` SQLite table `control_events`.
23. T23 `DONE` Idempotent schema creation/migration in `src/lib/db.ts`.
24. T24 `PARTIAL` Backward compatibility covered by existing verify suite; dedicated migration tests pending.

## Fase 2 — Integración runtime/control-plane (T25-T36)
25. T25 `PARTIAL` QueueJobV2 records and enqueue APIs implemented in DB layer.
26. T26 `DONE` Atomic claim for control jobs (`claimNextControlJob` transaction).
27. T27 `DONE` Job claim ownership via `claimed_by`.
28. T28 `DONE` Idempotency dedupe via unique `idempotency_key`.
29. T29 `DONE` `claimed_by_control_plane` sync in `jobs_control`.
30. T30 `DONE` Stale recovery for control jobs.
31. T31 `DONE` Dead-letter table with typed failure reason.
32. T32 `DONE` Dead-letter requeue exposed in `/api/control/requeue/dead/:id`.
33. T33 `PARTIAL` Shared queue integration exists at DB/API level; worker binding pending.
34. T34 `PARTIAL` SSE unified events includes new control events.
35. T35 `PARTIAL` Campaign history persistence active; richer report aggregation pending.
36. T36 `TODO` Dedicated concurrency stress tests for no-double-claim.

## Fase 3 — Bucle autónomo (T37-T52)
37. T37 `PARTIAL` Continuous daemon exists (`autonomous_noc_daemon.py`).
38. T38 `PARTIAL` Observer metrics exists (`campaign_dashboard.py`, control KPIs).
39. T39 `TODO` Optimizer hill-climbing loop.
40. T40 `TODO` Integrator-removal mode.
41. T41 `TODO` Parallel batch router caps by vertical.
42. T42 `PARTIAL` Canary lane wiring baseline exists.
43. T43 `PARTIAL` Canary comparator baseline exists.
44. T44 `PARTIAL` Auto-requeue policy implemented for queue/control jobs.
45. T45 `PARTIAL` Engine rotation policy baseline in orchestrator.
46. T46 `PARTIAL` Stalled rescue policy in supervisor loop.
47. T47 `PARTIAL` Draft promotion endpoint + supervisor integration.
48. T48 `PARTIAL` CI fixer script integrated.
49. T49 `PARTIAL` Review responder script integrated.
50. T50 `PARTIAL` Auto improvement issue script integrated.
51. T51 `PARTIAL` SLO checker script integrated.
52. T52 `TODO` End-to-end mocked GitHub loop tests.

## Fase 4 — TinyOffice V1 operativo (T53-T60)
53. T53 `TODO` Campaign Control panel.
54. T54 `TODO` Queue Lanes panel.
55. T55 `TODO` Risk Gates panel.
56. T56 `TODO` Verify Gate panel.
57. T57 `TODO` Canary panel.
58. T58 `TODO` Budget panel.
59. T59 `TODO` Self-improvement panel.
60. T60 `TODO` 2h markdown report export in TinyOffice UI.

## Fase 5 — Seguridad/compliance/coste (T61-T66)
61. T61 `TODO` Deny-first capability policy enforcement.
62. T62 `PARTIAL` `R:high` manual guardrail in policies/contracts.
63. T63 `PARTIAL` Budget defaults in config; active cost alarm loop pending.
64. T64 `PARTIAL` Runaway stop conditions partially available in daemon.
65. T65 `TODO` Strict workspace write allowlist enforcement.
66. T66 `TODO` Secret leak scanning over logs/events.

## Fase 6 — Pilot 72h (T67-T72)
67. T67 `TODO` 6h synthetic dry-run.
68. T68 `TODO` 24h guarded real run.
69. T69 `TODO` Optimizer parameter tuning pass.
70. T70 `TODO` 72h continuous run + incidents.
71. T71 `TODO` Close P0/P1 pilot incidents.
72. T72 `TODO` Tag `v1.0.0` and publish stable weekly ops runbook.

## Current Execution Commands
```bash
cd /Users/trabajo/Desktop/MetaClawOS
npm install
npm run build
make verify
./bin/metaclaw control status --verbose
./bin/metaclaw pilot run --hours 72
```

## Required Env for Full GitHub-Connected Autonomy
```bash
export GITHUB_REPOSITORY="<owner>/<repo>"
export GITHUB_TOKEN="<token>"
# optional
export GH_TOKEN="$GITHUB_TOKEN"
```

Without these vars, local queue/control still runs and `recover/stalled` works in degraded mode.
