$ErrorActionPreference = 'Stop'

function Get-RepoFromRemote {
  $url = git remote get-url origin 2>$null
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

$branch = if ($args.Count -gt 0) { $args[0] } else { "main" }

Write-Host "Configuring branch protection for '$branch' in $repo..."

$body = @{
  required_status_checks         = @{
    strict   = $true
    contexts = @("verify", "reviewer-exec")
  }
  enforce_admins                  = $false
  required_pull_request_reviews  = @{
    required_approving_review_count = 1
    dismiss_stale_reviews           = $true
  }
  restrictions                    = $null
  allow_force_pushes              = $false
  allow_deletions                 = $false
} | ConvertTo-Json -Depth 5 -Compress

$body | gh api --method PUT "repos/$repo/branches/$branch/protection" --input -

Write-Host "Branch protection applied to '$branch'."
Write-Host ""
Write-Host "Required checks: verify, reviewer-exec"
Write-Host "Required approvals: 1"
Write-Host "Dismiss stale reviews: true"
Write-Host "Force push: blocked"
