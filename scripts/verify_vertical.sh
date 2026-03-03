#!/usr/bin/env bash
set -euo pipefail

TARGET="${1:---all}"

run_python_checks() {
  echo "[verify-vertical] python compile checks..."
  python3 -m py_compile scripts/orchestrator/*.py

  echo "[verify-vertical] policy validation..."
  python3 scripts/orchestrator/validate_policies.py

  echo "[verify-vertical] orchestrator unit tests..."
  python3 -m unittest \
    scripts/orchestrator/test_live_demo.py \
    scripts/orchestrator/test_queue_stats.py \
    scripts/orchestrator/test_reset_issue.py \
    scripts/orchestrator/test_duel_setup.py \
    scripts/orchestrator/test_duel_scoreboard.py \
    scripts/orchestrator/test_ads_dual_probe.py \
    scripts/orchestrator/test_duel_seed_issues.py \
    scripts/orchestrator/test_duel_execute.py \
    scripts/orchestrator/test_mcp_ads_pro_seed_issues.py \
    scripts/orchestrator/test_mcp_ads_pro_scoreboard.py \
    scripts/orchestrator/test_dispatch_worker_overrides.py \
    scripts/orchestrator/test_mcp_ads_pro_connectors.py \
    scripts/orchestrator/test_supervisor_loop.py \
    scripts/orchestrator/test_validate_task_card_contract.py \
    scripts/orchestrator/test_worker_loop_autonomy.py \
    scripts/orchestrator/test_score_candidates.py \
    scripts/orchestrator/test_synthesize_task_cards.py \
    scripts/orchestrator/test_planner_loop.py \
    scripts/orchestrator/test_queue_health.py \
    scripts/orchestrator/test_auto_improvement_issue.py \
    scripts/orchestrator/test_autonomous_noc.py \
    scripts/orchestrator/test_autonomous_noc_control.py
}

run_docs_checks() {
  if command -v markdownlint >/dev/null 2>&1; then
    echo "[verify-vertical] markdownlint docs..."
    markdownlint docs/**/*.md
  else
    echo "[verify-vertical] markdownlint not installed; skipping docs lint"
  fi
}

run_front_checks() {
  if [ -f package.json ]; then
    echo "[verify-vertical] npm lint/test..."
    npm run lint --if-present
    npm test --if-present
  else
    echo "[verify-vertical] no package.json; skipping front checks"
  fi
}

run_backend_checks() {
  if [ -f pyproject.toml ] || [ -f requirements.txt ]; then
    echo "[verify-vertical] backend pytest..."
    python3 -m pytest -q
  else
    echo "[verify-vertical] no backend test manifest; skipping backend checks"
  fi
}

run_infra_checks() {
  if command -v actionlint >/dev/null 2>&1; then
    echo "[verify-vertical] actionlint workflows..."
    actionlint .github/workflows/*.yml
  else
    echo "[verify-vertical] actionlint not installed; skipping workflow lint"
  fi
}

case "$TARGET" in
  --all)
    run_python_checks
    run_infra_checks
    run_docs_checks
    run_front_checks
    run_backend_checks
    ;;
  V:infra|V:agents)
    run_python_checks
    run_infra_checks
    ;;
  V:docs)
    run_docs_checks
    ;;
  V:front)
    run_front_checks
    ;;
  V:backend)
    run_backend_checks
    ;;
  *)
    echo "[verify-vertical] unknown target: $TARGET"
    exit 2
    ;;
esac

echo "[verify-vertical] PASS ($TARGET)"
