#!/usr/bin/env bash
set -euo pipefail

get_repo_from_remote() {
  local url
  url="$(git remote get-url origin 2>/dev/null || true)"
  if [[ "$url" =~ github.com[:/]([^/]+)/([^/.]+)(\.git)?$ ]]; then
    echo "${BASH_REMATCH[1]}/${BASH_REMATCH[2]}"
    return 0
  fi
  return 1
}

REPO="${GITHUB_REPOSITORY:-}"
if [[ -z "$REPO" ]]; then
  REPO="$(get_repo_from_remote || true)"
fi

if [[ -z "$REPO" ]]; then
  echo "Could not detect repository. Set GITHUB_REPOSITORY=owner/repo" >&2
  exit 1
fi

BRANCH="${1:-main}"

echo "Configuring branch protection for '$BRANCH' in $REPO..."

gh api \
  --method PUT \
  "repos/$REPO/branches/$BRANCH/protection" \
  --field required_status_checks='{"strict":true,"contexts":["verify","reviewer-exec"]}' \
  --field enforce_admins=false \
  --field required_pull_request_reviews='{"required_approving_review_count":1,"dismiss_stale_reviews":true}' \
  --field restrictions=null \
  --field allow_force_pushes=false \
  --field allow_deletions=false

echo "Branch protection applied to '$BRANCH'."
echo ""
echo "Required checks: verify, reviewer-exec"
echo "Required approvals: 1"
echo "Dismiss stale reviews: true"
echo "Force push: blocked"
