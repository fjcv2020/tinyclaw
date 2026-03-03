param(
  [string]$RepoPath = (Resolve-Path (Join-Path $PSScriptRoot "..\..")),
  [string]$Vertical = "V:infra",
  [int]$RouterIntervalSeconds = 10,
  [bool]$ResetExisting = $true,
  [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Escape-WtSingleQuoted {
  param([string]$Text)
  return $Text.Replace("'", "''")
}

if (-not (Test-Path $RepoPath)) {
  throw "RepoPath no existe: $RepoPath"
}

$repoEscaped = Escape-WtSingleQuoted -Text $RepoPath
$verticalEscaped = Escape-WtSingleQuoted -Text $Vertical

if ($ResetExisting) {
  $patterns = @('scripts/orchestrator/queue_router.py','scripts/orchestrator/poll_queue.py','scripts/orchestrator/worker_loop.py','scripts/orchestrator/issue_console.ps1')
  Get-CimInstance Win32_Process |
    Where-Object {
      $cmd = $_.CommandLine
      $name = $_.Name
      (($name -match 'python|py|powershell') -and $cmd -and ($patterns | Where-Object { $cmd -like "*$_*" }))
    } |
    ForEach-Object {
      try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {}
    }

  $locksPath = Join-Path $RepoPath '.metaos/locks'
  if (Test-Path $locksPath) {
    Get-ChildItem $locksPath -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
  }
}

if (-not (Get-Command wt -ErrorAction SilentlyContinue)) {
  Write-Host "wt (Windows Terminal) no está disponible. Fallback al launcher de 3 ventanas." -ForegroundColor Yellow
  $fallback = Join-Path $PSScriptRoot 'open_live_terminals.ps1'
  & powershell -ExecutionPolicy Bypass -File $fallback -RepoPath $RepoPath -Vertical $Vertical -RouterIntervalSeconds $RouterIntervalSeconds -ResetExisting:$false @($DryRun)
  exit $LASTEXITCODE
}

$routerCmd = "`$Host.UI.RawUI.WindowTitle = 'MetaOS Router'; Set-Location '$repoEscaped'; while (`$true) { py scripts/orchestrator/queue_router.py; Start-Sleep -Seconds $RouterIntervalSeconds }"
$workerCmd = "`$Host.UI.RawUI.WindowTitle = 'MetaOS Worker $verticalEscaped'; Set-Location '$repoEscaped'; py scripts/orchestrator/worker_loop.py --vertical '$verticalEscaped'"
$issueCmd  = "`$Host.UI.RawUI.WindowTitle = 'MetaOS Issue Console'; Set-Location '$repoEscaped'; powershell -NoProfile -ExecutionPolicy Bypass -File scripts/orchestrator/issue_console.ps1 -Interactive"

$wtArgs = @(
  "new-tab", "--title", "MetaOS Router", "powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $routerCmd,
  ";", "split-pane", "-H", "--title", "MetaOS Worker $Vertical", "powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $workerCmd,
  ";", "split-pane", "-V", "--title", "MetaOS Issue Console", "powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $issueCmd
)

if ($DryRun) {
  Write-Host "[dry-run] wt $($wtArgs -join ' ')" -ForegroundColor Yellow
  exit 0
}

Start-Process -FilePath "wt" -ArgumentList $wtArgs | Out-Null
Write-Host "Listo. Se abrió una ventana de Windows Terminal con 3 panes (router + worker + issue console)." -ForegroundColor Green
