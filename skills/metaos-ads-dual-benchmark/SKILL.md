# SKILL: metaos-ads-dual-benchmark

## Purpose

Provide a unified, repeatable benchmark workflow for live read-only Google Ads + Meta Ads probing during MetaOS vs Composio evaluation.

## Command Contract

Run:

```bash
python3 scripts/orchestrator/ads_dual_probe.py --engine <metaos|composio> ...
```

Output:

- `benchmarks/ads_dual/output/<engine>/demo.json`

Required payload keys:

- `engine`
- `timestamp_utc`
- `google_ads_ok`
- `meta_ads_ok`
- `queries`
- `latency_ms`

## Required Inputs

- Google Ads: `customer_id`, `developer_token`, `access_token` (optional `login_customer_id`)
- Meta Ads: `ad_account_id`, `access_token`

## Guardrails

- Read-only queries only
- No mutation endpoints
- Fail benchmark if either provider probe fails (unless partial-success mode is explicitly enabled)

## Finish Criteria

1. Demo payload generated and valid.
2. Verify gate passes.
3. PR opened and linked to benchmark issue.
