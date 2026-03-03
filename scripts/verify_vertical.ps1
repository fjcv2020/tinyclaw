$ErrorActionPreference = 'Stop'

param(
  [string]$Vertical = '--all'
)

function Invoke-PythonChecks {
  Write-Host "[verify-vertical] python compile checks..."
  python -m py_compile scripts/orchestrator/*.py
  Write-Host "[verify-vertical] policy validation..."
  python scripts/orchestrator/validate_policies.py
  Write-Host "[verify-vertical] orchestrator unit tests..."
  python -m unittest `
    scripts/orchestrator/test_live_demo.py `
    scripts/orchestrator/test_queue_stats.py `
    scripts/orchestrator/test_reset_issue.py `
    scripts/orchestrator/test_duel_setup.py `
    scripts/orchestrator/test_duel_scoreboard.py `
    scripts/orchestrator/test_ads_dual_probe.py `
    scripts/orchestrator/test_duel_seed_issues.py `
    scripts/orchestrator/test_duel_execute.py `
    scripts/orchestrator/test_mcp_ads_pro_seed_issues.py `
    scripts/orchestrator/test_mcp_ads_pro_scoreboard.py `
    scripts/orchestrator/test_dispatch_worker_overrides.py `
    scripts/orchestrator/test_mcp_ads_pro_connectors.py `
    scripts/orchestrator/test_supervisor_loop.py `
    scripts/orchestrator/test_validate_task_card_contract.py `
    scripts/orchestrator/test_worker_loop_autonomy.py `
    scripts/orchestrator/test_score_candidates.py `
    scripts/orchestrator/test_synthesize_task_cards.py `
    scripts/orchestrator/test_planner_loop.py `
    scripts/orchestrator/test_queue_health.py `
    scripts/orchestrator/test_auto_improvement_issue.py `
    scripts/orchestrator/test_autonomous_noc.py `
    scripts/orchestrator/test_autonomous_noc_control.py
}

function Invoke-DocsChecks {
  if (Get-Command markdownlint -ErrorAction SilentlyContinue) {
    Write-Host "[verify-vertical] markdownlint docs..."
    markdownlint docs/**/*.md
  } else {
    Write-Host "[verify-vertical] markdownlint not installed; skipping docs lint"
  }
}

function Invoke-FrontChecks {
  if (Test-Path package.json) {
    Write-Host "[verify-vertical] npm lint/test..."
    npm run lint --if-present
    npm test --if-present
  } else {
    Write-Host "[verify-vertical] no package.json; skipping front checks"
  }
}

function Invoke-BackendChecks {
  if ((Test-Path pyproject.toml) -or (Test-Path requirements.txt)) {
    Write-Host "[verify-vertical] backend pytest..."
    python -m pytest -q
  } else {
    Write-Host "[verify-vertical] no backend test manifest; skipping backend checks"
  }
}

function Invoke-InfraChecks {
  if (Get-Command actionlint -ErrorAction SilentlyContinue) {
    Write-Host "[verify-vertical] actionlint workflows..."
    actionlint .github/workflows/*.yml
  } else {
    Write-Host "[verify-vertical] actionlint not installed; skipping workflow lint"
  }
}

switch ($Vertical) {
  '--all' {
    Invoke-PythonChecks
    Invoke-InfraChecks
    Invoke-DocsChecks
    Invoke-FrontChecks
    Invoke-BackendChecks
  }
  'V:infra' { Invoke-PythonChecks; Invoke-InfraChecks }
  'V:agents' { Invoke-PythonChecks; Invoke-InfraChecks }
  'V:docs' { Invoke-DocsChecks }
  'V:front' { Invoke-FrontChecks }
  'V:backend' { Invoke-BackendChecks }
  default {
    Write-Error "[verify-vertical] unknown target: $Vertical"
  }
}

Write-Host "[verify-vertical] PASS ($Vertical)"
