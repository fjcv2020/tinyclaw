# MCP Ads Pro — Google Ads + Meta Ads connectors

Read-only MCP connectors and a unified skill for live ad analytics.

## Modules

| File | Description |
|------|-------------|
| `mcp_google_ads.py` | Google Ads API v21 connector (GAQL search stream) |
| `mcp_meta_ads.py` | Meta Marketing API v20.0 connector (Graph API insights) |
| `unified_ads_skill.py` | Unified skill wrapping both connectors |
| `test_mcp_connectors.py` | Unit tests for all connectors and the unified skill |

## Credentials

All credentials are read from **environment variables only** — never hardcoded.

### Google Ads

| Variable | Required | Description |
|----------|----------|-------------|
| `GOOGLE_ADS_CUSTOMER_ID` | Yes | Ads customer ID (digits only) |
| `GOOGLE_ADS_DEVELOPER_TOKEN` | Yes | Developer token |
| `GOOGLE_ADS_ACCESS_TOKEN` | Yes | OAuth2 access token |
| `GOOGLE_ADS_LOGIN_CUSTOMER_ID` | No | Manager account ID (MCC) |

### Meta Ads

| Variable | Required | Description |
|----------|----------|-------------|
| `META_AD_ACCOUNT_ID` | Yes | Ad account id, e.g. `act_123456789` |
| `META_ACCESS_TOKEN` | Yes | Long-lived user or system-user token |

## Supported queries

All three query types are available on both connectors and through the unified skill.

| Query | Description |
|-------|-------------|
| `yesterday_cost` | Total spend/cost for yesterday |
| `campaign_breakdown` | Per-campaign impressions, clicks, spend (last 7 days) |
| `date_range` | Metrics for an arbitrary YYYY-MM-DD range |

## Usage examples

### Individual connectors

```python
from benchmarks.mcp_ads_pro.mcp_google_ads import GoogleAdsMCPConnector
from benchmarks.mcp_ads_pro.mcp_meta_ads import MetaAdsMCPConnector

google = GoogleAdsMCPConnector()
print(google.query_yesterday_cost())

meta = MetaAdsMCPConnector()
print(meta.query_campaign_breakdown())
```

### Unified skill

```python
from benchmarks.mcp_ads_pro.unified_ads_skill import UnifiedAdsSkill

skill = UnifiedAdsSkill()

# Yesterday's cost from both platforms
result = skill.query_yesterday_cost()
print(result["google"])  # Google Ads result
print(result["meta"])    # Meta Ads result

# Campaign breakdown (last 7 days)
result = skill.query_campaign_breakdown()

# Custom date range
result = skill.query_date_range("2026-02-01", "2026-02-28")
```

## Error handling

Invalid or expired tokens are caught as `InvalidTokenError` inside each connector and returned as structured error responses — the application does not crash.

```python
from benchmarks.mcp_ads_pro.mcp_google_ads import (
    GoogleAdsMCPConnector,
    InvalidTokenError,
)

connector = GoogleAdsMCPConnector()
try:
    result = connector.query_yesterday_cost()
except InvalidTokenError as exc:
    print(f"Token problem: {exc}")
```

The unified skill wraps token errors automatically — no exception escapes:

```python
result = skill.query_yesterday_cost()
if not result["google"]["ok"]:
    print(result["google"]["error"])  # e.g. "InvalidTokenError: ..."
if not result["meta"]["ok"]:
    print(result["meta"]["error"])    # e.g. "InvalidTokenError: ..."
```

### Running the tests

```bash
python3 -m unittest benchmarks/mcp_ads_pro/test_mcp_connectors.py -v
```

## Running the benchmark

See [RUNBOOK.md](RUNBOOK.md) for full instructions.

```bash
# Verify green gate
make verify
```
