param(
  [switch]$Interactive
)

$ErrorActionPreference = 'Stop'

function New-MetaOSIssue {
  param(
    [string]$Title = "[V:infra][R:low] Live demo worker routing",
    [string]$Vertical = "V:infra",
    [string]$Risk = "R:low",
    [string]$Priority = "P:low",
    [string]$Objective = "Crear `scripts/orchestrator/live_demo.py` que imprima exactamente `[live-demo] ok`."
  )

  $repo = $env:GITHUB_REPOSITORY
  if (-not $repo) {
    $repo = "fjcv2020/MetaOS"
  }

  $body = @"
## Task Card

**Objetivo**: $Objective
**Vertical**: $Vertical
**Riesgo**: $Risk
**Prioridad**: $Priority
**Execution Lane**: metaos

**Scope permitido**
- scripts/orchestrator/

**NO tocar**
- policies/
- .github/workflows/
- skills/
- docs/

**Acceptance Criteria**
- [ ] AC1: existe `live_demo.py` con entrypoint ejecutable.
- [ ] AC2: `py scripts/orchestrator/live_demo.py` imprime exactamente `[live-demo] ok`.
- [ ] AC3: no modifica rutas fuera de scope.

**Definition of Done**
- [ ] comando de AC2 funciona.
- [ ] verify PASS.
"@

  gh issue create --repo $repo --title $Title --body $body --label $Vertical --label $Risk --label "S:ready-for-agent"
}

Write-Host "MetaOS Issue Console listo." -ForegroundColor Cyan
Write-Host "Comando rápido: New-MetaOSIssue" -ForegroundColor Green
Write-Host "Modo interactivo: escribe 'new' para crear issue default, 'help' o 'exit'." -ForegroundColor DarkGray

if ($Interactive) {
  while ($true) {
    $line = Read-Host "metaos-issue"
    if (-not $line) {
      continue
    }

    switch -Regex ($line.Trim()) {
      '^exit$' { break }
      '^help$' {
        Write-Host "Comandos: new | new infra|front|backend|docs|agents | exit"
        continue
      }
      '^new$' {
        New-MetaOSIssue | Out-Host
        continue
      }
      '^new\s+(infra|front|backend|docs|agents)$' {
        $map = @{
          'infra' = 'V:infra'
          'front' = 'V:front'
          'backend' = 'V:backend'
          'docs' = 'V:docs'
          'agents' = 'V:agents'
        }
        $key = $Matches[1]
        $vertical = $map[$key]
        $title = "[$vertical][R:low] Live demo worker routing"
        New-MetaOSIssue -Title $title -Vertical $vertical -Risk "R:low" | Out-Host
        continue
      }
      default {
        Write-Host "Comando no reconocido. Usa 'help'." -ForegroundColor Yellow
      }
    }
  }
}
