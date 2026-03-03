#!/usr/bin/env python3
"""
mcp_meta_ads.py

Meta Ads MCP connector - read-only live API queries (Marketing API v20).

Credentials are read from environment variables:
  META_AD_ACCOUNT_ID   - Ad account id, e.g. "act_123456789"
  META_ACCESS_TOKEN    - User or system-user long-lived access token

No credentials are hardcoded. Pass them via environment or constructor kwargs.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import Any

API_VERSION = "v20.0"
BASE_URL = "https://graph.facebook.com"


class InvalidTokenError(Exception):
    """Raised when the Meta access token is invalid or expired (HTTP 190/401/403)."""


class MetaAdsCredentials:
    """Container for Meta Ads API credentials sourced from env vars."""

    def __init__(
        self,
        ad_account_id: str = "",
        access_token: str = "",
    ) -> None:
        self.ad_account_id = ad_account_id or os.environ.get("META_AD_ACCOUNT_ID", "")
        self.access_token = access_token or os.environ.get("META_ACCESS_TOKEN", "")

    def normalised_account_id(self) -> str:
        """Return account ID with required 'act_' prefix."""
        aid = self.ad_account_id.strip()
        if aid and not aid.startswith("act_"):
            return f"act_{aid}"
        return aid

    def is_valid(self) -> bool:
        return bool(self.ad_account_id and self.access_token)


class MetaAdsMCPConnector:
    """
    MCP-style connector for Meta Ads (read-only).

    Supports three query types:
    - query_yesterday_cost(): total spend for yesterday
    - query_campaign_breakdown(): spend/impressions/clicks breakdown per campaign (last 7 days)
    - query_date_range(start, end): metrics for an arbitrary YYYY-MM-DD range
    """

    def __init__(
        self,
        credentials: MetaAdsCredentials | None = None,
        api_version: str = API_VERSION,
        timeout: int = 30,
    ) -> None:
        self.credentials = credentials if credentials is not None else MetaAdsCredentials()
        self.api_version = api_version
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        """
        Execute a GET request against the Meta Graph API.
        Returns a result dict with ok/error/data/latency_ms keys.
        """
        if not self.credentials.is_valid():
            return {
                "ok": False,
                "error": "Missing Meta Ads credentials. Set META_AD_ACCOUNT_ID and META_ACCESS_TOKEN.",
                "rows": 0,
                "data": [],
                "latency_ms": 0,
            }

        params["access_token"] = self.credentials.access_token
        query_string = urllib.parse.urlencode(params)
        url = f"{BASE_URL}/{self.api_version}/{path}?{query_string}"

        req = urllib.request.Request(url, method="GET")
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                latency_ms = int((time.perf_counter() - started) * 1000)
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw else {}
                data = parsed.get("data", parsed)
                rows = len(data) if isinstance(data, list) else (1 if data else 0)
                return {"ok": True, "rows": rows, "data": data, "latency_ms": latency_ms}
        except urllib.error.HTTPError as err:
            latency_ms = int((time.perf_counter() - started) * 1000)
            body = err.read().decode("utf-8", errors="ignore")
            # Meta returns OAuth token errors as HTTP 400 with code 190, or HTTP 401/403
            if err.code in (401, 403) or (err.code == 400 and '"code": 190' in body):
                raise InvalidTokenError(
                    f"Meta Ads token invalid or expired (HTTP {err.code}): {body}"
                ) from err
            return {
                "ok": False,
                "error": body or str(err),
                "status": err.code,
                "rows": 0,
                "data": [],
                "latency_ms": latency_ms,
            }
        except Exception as exc:  # noqa: BLE001
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "ok": False,
                "error": str(exc),
                "rows": 0,
                "data": [],
                "latency_ms": latency_ms,
            }

    # ------------------------------------------------------------------
    # Public query interface
    # ------------------------------------------------------------------

    def query_yesterday_cost(self) -> dict[str, Any]:
        """Return total spend for yesterday across all campaigns."""
        yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        account_id = self.credentials.normalised_account_id()
        params = {
            "fields": "campaign_id,campaign_name,spend",
            "level": "campaign",
            "time_range": json.dumps({"since": yesterday, "until": yesterday}),
            "limit": "500",
        }
        result = self._get(f"{account_id}/insights", params)
        result["query_type"] = "yesterday_cost"
        result["date"] = yesterday
        return result

    def query_campaign_breakdown(self) -> dict[str, Any]:
        """Return impressions/clicks/spend breakdown per campaign for the last 7 days."""
        account_id = self.credentials.normalised_account_id()
        params = {
            "fields": "campaign_id,campaign_name,impressions,clicks,spend",
            "level": "campaign",
            "date_preset": "last_7_days",
            "limit": "50",
        }
        result = self._get(f"{account_id}/insights", params)
        result["query_type"] = "campaign_breakdown"
        return result

    def query_date_range(self, start_date: str, end_date: str) -> dict[str, Any]:
        """
        Return campaign metrics for an arbitrary date range.

        Args:
            start_date: ISO date string YYYY-MM-DD (inclusive)
            end_date:   ISO date string YYYY-MM-DD (inclusive)
        """
        account_id = self.credentials.normalised_account_id()
        params = {
            "fields": "campaign_id,campaign_name,impressions,clicks,spend",
            "level": "campaign",
            "time_range": json.dumps({"since": start_date, "until": end_date}),
            "limit": "100",
        }
        result = self._get(f"{account_id}/insights", params)
        result["query_type"] = "date_range"
        result["start_date"] = start_date
        result["end_date"] = end_date
        return result
