$ErrorActionPreference = 'Continue'

$checks = @()

function Add-Check {
  param(
    [string]$Name,
    [bool]$Ok,
    [string]$Details
  )
  $checks += [PSCustomObject]@{
    Name = $Name
    Ok = $Ok
    Details = $Details
  }
}

function Test-Cmd {
  param([string]$Command)
  return [bool](Get-Command $Command -ErrorAction SilentlyContinue)
}

Write-Host "MetaOS prerequisite check (Windows)" -ForegroundColor Cyan

Add-Check -Name 'Git installed' -Ok (Test-Cmd git) -Details 'Required for repo and branches'
Add-Check -Name 'Python3 installed' -Ok (Test-Cmd python) -Details 'Required for orchestrator scripts'
Add-Check -Name 'GitHub CLI installed' -Ok (Test-Cmd gh) -Details 'Required for GitHub automation'
Add-Check -Name 'Make installed (optional on Windows)' -Ok (Test-Cmd make) -Details 'Optional in Windows, required in macOS flow'
Add-Check -Name 'Claude CLI installed' -Ok (Test-Cmd claude) -Details 'Worker for V:front and V:agents'
Add-Check -Name 'Codex CLI installed' -Ok (Test-Cmd codex) -Details 'Worker for V:backend and V:infra'

$repoChecks = @(
  '.github/ISSUE_TEMPLATE/task_card.md',
  '.github/PULL_REQUEST_TEMPLATE.md',
  '.github/workflows/verify.yml',
  'policies/budget_limits.yml',
  'policies/reviewer_matrix.yml',
  'policies/merge_rules.yml',
  'policies/path_locks.yml',
  'policies/slos.yml',
  'scripts/verify.sh',
  'scripts/verify_vertical.ps1',
  'scripts/verify.ps1',
  'AGENTS.md'
)

foreach ($path in $repoChecks) {
  Add-Check -Name "File exists: $path" -Ok (Test-Path $path) -Details 'Repository baseline requirement'
}

$ghAuthOk = $false
if (Test-Cmd gh) {
  gh auth status *> $null
  if ($LASTEXITCODE -eq 0) { $ghAuthOk = $true }
}
Add-Check -Name 'GitHub CLI authenticated' -Ok $ghAuthOk -Details 'Run gh auth login if false'

$pass = 0
$fail = 0

foreach ($check in $checks) {
  if ($check.Ok) {
    Write-Host "[PASS] $($check.Name)" -ForegroundColor Green
    $pass++
  } else {
    Write-Host "[FAIL] $($check.Name)" -ForegroundColor Red
    Write-Host "       $($check.Details)" -ForegroundColor DarkYellow
    $fail++
  }
}

Write-Host ""
Write-Host "Summary: $pass pass / $fail fail"

if ($fail -gt 0) {
  exit 1
}

exit 0
