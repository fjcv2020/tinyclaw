# MCP Ads Pro Benchmark Runbook

Benchmark objetivo: comparar calidad de proyecto completo MCP+Skill entre stacks y runners:
- Stacks: `metaos`, `composio`
- Runners: `codex`, `claude`
- Contenders: `metaos_codex`, `composio_codex`, `metaos_claude`, `composio_claude`

## 1) Seed de issues del benchmark

```bash
python3 scripts/orchestrator/mcp_ads_pro_seed_issues.py \
  --cohort mcp-ads-pro-2026w10 \
  --create-gh-issues
```

Genera 4 issues y manifest en:
- `benchmarks/mcp_ads_pro/output/issue_seed/manifest.json`

## 2) Ejecución por contender

Cada contender debe trabajar su issue y entregar:
- PR abierta enlazada al issue
- `make verify` PASS
- `benchmarks/mcp_ads_pro/output/submissions/<contender_id>.json`

Usa plantilla:
- `benchmarks/mcp_ads_pro/submission_template.json`

## 3) Validación y score final

```bash
python3 scripts/orchestrator/mcp_ads_pro_scoreboard.py
```

Salida:
- `benchmarks/mcp_ads_pro/output/scoreboard.json`

## 4) Regla de ganador

1. Elegibles: cumplen hard gates (`verify`, PR, Google OK, Meta OK).
2. Gana el mayor `quality_score` (0-100).
3. Empate: menor `completed_at_utc`.
4. Si nadie es elegible: fallback al mayor `quality_score` global.

## 5) Credenciales (live)

Variables mínimas esperadas por los MCP/connectors:
- `GOOGLE_ADS_*` (customer id, developer token, access token, login customer id opcional)
- `META_*` (ad account id, access token)

Nunca incluir secretos en PR ni en submission.

