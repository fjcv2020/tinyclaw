#!/usr/bin/env bash
set -euo pipefail

PASS=0
FAIL=0

check_cmd() {
  local name="$1"
  local cmd="$2"
  local details="$3"

  if command -v "$cmd" >/dev/null 2>&1; then
    echo "[PASS] ${name}"
    PASS=$((PASS + 1))
  else
    echo "[FAIL] ${name}"
    echo "       ${details}"
    FAIL=$((FAIL + 1))
  fi
}

check_file() {
  local path="$1"
  if [ -f "$path" ]; then
    echo "[PASS] File exists: ${path}"
    PASS=$((PASS + 1))
  else
    echo "[FAIL] File exists: ${path}"
    echo "       Repository baseline requirement"
    FAIL=$((FAIL + 1))
  fi
}

echo "MetaOS prerequisite check (macOS/Linux)"

check_cmd "Git installed" git "Required for repo and branches"
check_cmd "Python3 installed" python3 "Required for orchestrator scripts"
check_cmd "GitHub CLI installed" gh "Required for GitHub automation"
check_cmd "Make installed" make "Required for make verify"
check_cmd "Claude CLI installed" claude "Worker for V:front and V:agents"
check_cmd "Codex CLI installed" codex "Worker for V:backend and V:infra"

for p in \
  ".github/ISSUE_TEMPLATE/task_card.md" \
  ".github/PULL_REQUEST_TEMPLATE.md" \
  ".github/workflows/verify.yml" \
  "policies/budget_limits.yml" \
  "policies/reviewer_matrix.yml" \
  "policies/merge_rules.yml" \
  "policies/path_locks.yml" \
  "policies/slos.yml" \
  "scripts/verify.sh" \
  "scripts/verify_vertical.sh" \
  "AGENTS.md"
do
  check_file "$p"
done

if command -v gh >/dev/null 2>&1; then
  if gh auth status >/dev/null 2>&1; then
    echo "[PASS] GitHub CLI authenticated"
    PASS=$((PASS + 1))
  else
    echo "[FAIL] GitHub CLI authenticated"
    echo "       Run gh auth login"
    FAIL=$((FAIL + 1))
  fi
fi

echo ""
echo "Summary: ${PASS} pass / ${FAIL} fail"

if [ "$FAIL" -gt 0 ]; then
  exit 1
fi
