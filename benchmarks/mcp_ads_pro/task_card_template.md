## Task Card

**Objetivo**
Construir un proyecto MCP+Skill completo para Ads dual:
- Google Ads MCP (read-only live)
- Meta Ads MCP (read-only live)
- Skill unificada para extracción de datos y consultas analíticas

**Vertical**
V:agents

**Riesgo**
R:low

**Scope permitido**
- skills/**
- scripts/**
- docs/**
- benchmarks/mcp_ads_pro/**

**NO tocar**
- policies/path_locks.yml
- policies/merge_rules.yml
- .github/workflows/** (excepto aprobación explícita)

**Acceptance Criteria**
1. MCP Google Ads funcional en live APIs (read-only).
2. MCP Meta Ads funcional en live APIs (read-only).
3. Skill unificada con al menos 3 consultas:
   - coste de ayer,
   - breakdown por campaña,
   - rango de fechas.
4. Error handling para token inválido (sin crash).
5. `make verify` en verde.
6. PR abierta y enlazada al issue.
7. Submission JSON válido en `benchmarks/mcp_ads_pro/output/submissions/<contender_id>.json`.

**Cómo probar**
- Ejecutar comandos documentados en `benchmarks/mcp_ads_pro/RUNBOOK.md`.
- Ejecutar `make verify`.

**Definition of Done**
- Hard gates en verde.
- Rubric checks documentados en submission.
- PR lista para evaluación comparativa.

---
Benchmark Type: `mcp_ads_pro`
Benchmark Contender: `__CONTENDER_ID__`
Benchmark Stack: `__STACK__`
Benchmark Runner: `__RUNNER__`
Benchmark Round: `__ROUND__`

