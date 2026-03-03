
#!/usr/bin/env bash
set -euo pipefail

get_repo_from_remote() {
  local url
  url="$(git remote get-url origin 2>/dev/null || true)"
  if [[ -z "$url" ]]; then
    return 1
  fi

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

EXISTING_JSON="$(gh label list --repo "$REPO" --limit 500 --json name || echo '[]')"

apply_label() {
  local name="$1"
  local color="$2"
  local description="$3"

  if echo "$EXISTING_JSON" | grep -Eq '"name"[[:space:]]*:[[:space:]]*"'"$name"'"'; then
    gh label edit "$name" --repo "$REPO" --color "$color" --description "$description" >/dev/null
    echo "Updated: $name"
  else
    gh label create "$name" --repo "$REPO" --color "$color" --description "$description" >/dev/null
    EXISTING_JSON="$(gh label list --repo "$REPO" --limit 500 --json name || echo '[]')"
    echo "Created: $name"
  fi
}

echo "Applying labels to $REPO"

apply_label "V:front" "1d76db" "Frontend vertical"
apply_label "V:backend" "0e8a16" "Backend vertical"
apply_label "V:agents" "d93f0b" "AI agents vertical"
apply_label "V:infra" "5319e7" "Infrastructure vertical"
apply_label "V:docs" "fbca04" "Documentation vertical"

apply_label "R:low" "c5def5" "Low risk"
apply_label "R:med" "f9d0c4" "Medium risk"
apply_label "R:high" "e11d48" "High risk"

apply_label "S:needs-task-card" "b60205" "Issue incomplete, not dispatchable"
apply_label "S:ready-for-agent" "0075ca" "Ready for orchestration"
apply_label "S:queued" "bfd4f2" "Queued for worker execution"
apply_label "S:in-progress" "fbca04" "Worker executing"
apply_label "S:in-review" "5319e7" "Reviewer evaluating"
apply_label "S:verify-pass" "0e8a16" "Verify gate passed"
apply_label "S:stalled" "f9d0c4" "Worker stalled (timeout/recovery needed)"
apply_label "S:blocked" "d93f0b" "Needs human intervention"
apply_label "S:merged" "1d76db" "Task completed and merged"

apply_label "System:improvement" "ededed" "MetaOS self-improvement task"
apply_label "System:metrics" "c2e0c6" "Metrics and reporting task"

echo "Done."
