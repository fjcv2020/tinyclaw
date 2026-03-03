#!/usr/bin/env bash
set -euo pipefail

VERTICAL="${1:---all}"

echo "[verify] fail-flag sanity..."
if [ -f ".metaos/verify_fail.flag" ]; then
  echo "[verify] Found .metaos/verify_fail.flag"
  exit 1
fi

echo "[verify] policy files present..."
test -f policies/budget_limits.yml
test -f policies/reviewer_matrix.yml
test -f policies/reviewer_exec_matrix.json
test -f policies/merge_rules.yml
test -f policies/path_locks.yml
test -f policies/slos.yml

echo "[verify] templates present..."
test -f .github/ISSUE_TEMPLATE/task_card.md
test -f .github/PULL_REQUEST_TEMPLATE.md
test -f .github/workflows/reviewer-exec.yml
test -f scripts/orchestrator/reviewer_exec.py
test -f scripts/orchestrator/queue_router.py
test -f scripts/orchestrator/worker_loop.py
test -f scripts/orchestrator/autonomous_noc.py
test -f scripts/orchestrator/autonomous_noc_daemon.py
test -f scripts/orchestrator/autonomous_noc_control.py
test -f scripts/orchestrator/auto_improvement_issue.py
test -f scripts/orchestrator/open_live_terminals.ps1
test -f scripts/orchestrator/issue_console.ps1
test -f scripts/verify_vertical.sh

echo "[verify] skills layer present..."
test -f skills/metaos-task-card/SKILL.md
test -f skills/metaos-worker-front/SKILL.md
test -f skills/metaos-worker-backend/SKILL.md
test -f skills/metaos-reviewer/SKILL.md
test -f skills/metaos-memory/SKILL.md

echo "[verify] memory layer present..."
test -f .metaos/memory/worker_learnings.md
test -f .metaos/memory/reviewer_patterns.md

echo "[verify] executable checks..."
bash scripts/verify_vertical.sh "$VERTICAL"

echo "[verify] PASS"
