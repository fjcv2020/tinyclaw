param(
  [string]$RepoPath = (Resolve-Path (Join-Path $PSScriptRoot "..\..")),
  [string]$Vertical = "V:infra",
  [int]$RouterIntervalSeconds = 10,
  [bool]$ResetExisting = $true,
  [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Start-MetaOSTerminal {
  param(
    [string]$Title,
    [string]$Command
  )

  $fullCommand = "`$Host.UI.RawUI.WindowTitle = '$Title'; Set-Location '$RepoPath'; $Command"
  if ($DryRun) {
    Write-Host "[dry-run] $Title" -ForegroundColor Yellow
    Write-Host "           $fullCommand" -ForegroundColor DarkGray
    return
  }

  Start-Process -FilePath "powershell" -ArgumentList @(
    "-NoExit",
    "-ExecutionPolicy", "Bypass",
    "-Command", $fullCommand
  ) | Out-Null
}

if (-not (Test-Path $RepoPath)) {
  throw "RepoPath no existe: $RepoPath"
}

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

$routerCmd = "while (`$true) { py scripts/orchestrator/queue_router.py; Start-Sleep -Seconds $RouterIntervalSeconds }"
$workerCmd = "py scripts/orchestrator/worker_loop.py --vertical '$Vertical'"
$issueCmd = "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/orchestrator/issue_console.ps1 -Interactive"

Start-MetaOSTerminal -Title "MetaOS Router" -Command $routerCmd
Start-MetaOSTerminal -Title "MetaOS Worker $Vertical" -Command $workerCmd
Start-MetaOSTerminal -Title "MetaOS Issue Console" -Command $issueCmd

Write-Host "Listo. Se abren 3 terminales: Router, Worker ($Vertical), Issue Console." -ForegroundColor Green
if ($DryRun) {
  Write-Host "No se abrieron ventanas porque usaste -DryRun." -ForegroundColor Yellow
}
