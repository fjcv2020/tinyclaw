$ErrorActionPreference = 'Stop'

[string]$Vertical = if ($args.Count -gt 0) { $args[0] } else { '--all' }

Write-Host "[verify] policy files present..."
$required = @(
  'policies/budget_limits.yml',
  'policies/reviewer_matrix.yml',
  'policies/reviewer_exec_matrix.json',
  'policies/merge_rules.yml',
  'policies/path_locks.yml',
  'policies/slos.yml',
  '.github/ISSUE_TEMPLATE/task_card.md',
  '.github/PULL_REQUEST_TEMPLATE.md',
  '.github/workflows/reviewer-exec.yml',
  'scripts/orchestrator/reviewer_exec.py',
  'scripts/orchestrator/queue_router.py',
  'scripts/orchestrator/worker_loop.py',
  'scripts/orchestrator/autonomous_noc.py',
  'scripts/orchestrator/autonomous_noc_daemon.py',
  'scripts/orchestrator/autonomous_noc_control.py',
  'scripts/orchestrator/auto_improvement_issue.py',
  'scripts/verify_vertical.ps1',
  'scripts/orchestrator/open_live_terminals.ps1',
  'scripts/orchestrator/issue_console.ps1'
)

foreach ($path in $required) {
  if (-not (Test-Path $path)) {
    Write-Error "Missing required file: $path"
  }
}

Write-Host "[verify] skills layer present..."
$skills = @(
  'skills/metaos-task-card/SKILL.md',
  'skills/metaos-worker-front/SKILL.md',
  'skills/metaos-worker-backend/SKILL.md',
  'skills/metaos-reviewer/SKILL.md',
  'skills/metaos-memory/SKILL.md'
)
foreach ($path in $skills) {
  if (-not (Test-Path $path)) {
    Write-Error "Missing skill file: $path"
  }
}

Write-Host "[verify] memory layer present..."
$memory = @(
  '.metaos/memory/worker_learnings.md',
  '.metaos/memory/reviewer_patterns.md'
)
foreach ($path in $memory) {
  if (-not (Test-Path $path)) {
    Write-Error "Missing memory file: $path"
  }
}

Write-Host "[verify] fail-flag sanity..."
if (Test-Path '.metaos/verify_fail.flag') {
  Write-Error 'Found .metaos/verify_fail.flag'
}

Write-Host "[verify] executable checks..."
& powershell -ExecutionPolicy Bypass -File scripts/verify_vertical.ps1 $Vertical

Write-Host "[verify] PASS"
