#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

export GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-fjcv2020/MetaOS}"
export AUTONOC_INTERVAL_SEC="${AUTONOC_INTERVAL_SEC:-1800}"
export AUTONOC_FAIL_FAST_AFTER="${AUTONOC_FAIL_FAST_AFTER:-5}"

if [[ -z "${GH_TOKEN:-}" && -z "${GITHUB_TOKEN:-}" ]]; then
  export GH_TOKEN="$(gh auth token)"
fi

mkdir -p .metaos/planner

exec python3 scripts/orchestrator/autonomous_noc_daemon.py \
  --interval-sec "${AUTONOC_INTERVAL_SEC}" \
  --fail-fast-after "${AUTONOC_FAIL_FAST_AFTER}" \
  --repo "${GITHUB_REPOSITORY}" \
  --summary-out ".metaos/planner/autonomous_noc_daemon_last.json"
