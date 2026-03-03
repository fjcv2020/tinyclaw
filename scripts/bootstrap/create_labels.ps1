$ErrorActionPreference = 'Stop'

function Get-RepoFromRemote {
  $url = git remote get-url origin 2>$null
  if (-not $url) { return $null }

  if ($url -match 'github\.com[:/](?<owner>[^/]+)/(?<repo>[^/.]+)(\.git)?$') {
    return "$($Matches.owner)/$($Matches.repo)"
  }

  return $null
}

$repo = $env:GITHUB_REPOSITORY
if (-not $repo) {
  $repo = Get-RepoFromRemote
}

if (-not $repo) {
  throw "Could not detect repository. Set GITHUB_REPOSITORY=owner/repo"
}

$labels = @(
  @{ name = 'V:front'; color = '1d76db'; description = 'Frontend vertical' },
  @{ name = 'V:backend'; color = '0e8a16'; description = 'Backend vertical' },
  @{ name = 'V:agents'; color = 'd93f0b'; description = 'AI agents vertical' },
  @{ name = 'V:infra'; color = '5319e7'; description = 'Infrastructure vertical' },
  @{ name = 'V:docs'; color = 'fbca04'; description = 'Documentation vertical' },

  @{ name = 'R:low'; color = 'c5def5'; description = 'Low risk' },
  @{ name = 'R:med'; color = 'f9d0c4'; description = 'Medium risk' },
  @{ name = 'R:high'; color = 'e11d48'; description = 'High risk' },

  @{ name = 'S:needs-task-card'; color = 'b60205'; description = 'Issue incomplete, not dispatchable' },
  @{ name = 'S:ready-for-agent'; color = '0075ca'; description = 'Ready for orchestration' },
  @{ name = 'S:queued'; color = 'bfd4f2'; description = 'Queued for worker execution' },
  @{ name = 'S:in-progress'; color = 'fbca04'; description = 'Worker executing' },
  @{ name = 'S:in-review'; color = '5319e7'; description = 'Reviewer evaluating' },
  @{ name = 'S:verify-pass'; color = '0e8a16'; description = 'Verify gate passed' },
  @{ name = 'S:stalled'; color = 'f9d0c4'; description = 'Worker stalled (timeout/recovery needed)' },
  @{ name = 'S:blocked'; color = 'd93f0b'; description = 'Needs human intervention' },
  @{ name = 'S:merged'; color = '1d76db'; description = 'Task completed and merged' },

  @{ name = 'System:improvement'; color = 'ededed'; description = 'MetaOS self-improvement task' },
  @{ name = 'System:metrics'; color = 'c2e0c6'; description = 'Metrics and reporting task' }
)

Write-Host "Applying labels to $repo"

$existing = @{}
$json = gh label list --repo $repo --limit 500 --json name
if ($LASTEXITCODE -eq 0 -and $json) {
  ($json | ConvertFrom-Json) | ForEach-Object { $existing[$_.name] = $true }
}

foreach ($label in $labels) {
  $exists = $existing.ContainsKey($label.name)

  if ($exists) {
    gh label edit "$($label.name)" --repo $repo --color "$($label.color)" --description "$($label.description)" *> $null
    Write-Host "Updated: $($label.name)"
  } else {
    gh label create "$($label.name)" --repo $repo --color "$($label.color)" --description "$($label.description)" *> $null
    Write-Host "Created: $($label.name)"
  }
}

Write-Host "Done."
