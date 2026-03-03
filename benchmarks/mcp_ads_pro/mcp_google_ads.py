#!/usr/bin/env python3
"""
mcp_google_ads.py

Google Ads MCP connector - read-only live API queries.

Credentials are read from environment variables:
  GOOGLE_ADS_CUSTOMER_ID
  GOOGLE_ADS_DEVELOPER_TOKEN
  GOOGLE_ADS_ACCESS_TOKEN
  GOOGLE_ADS_LOGIN_CUSTOMER_ID (optional)

No credentials are hardcoded. Pass them via environment or constructor kwargs.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from typing import Any

API_VERSION = "v21"
BASE_URL = "https://googleads.googleapis.com"


class InvalidTokenError(Exception):
    """Raised when the Google Ads token is invalid or expired (HTTP 401/403)."""


class GoogleAdsCredentials:
    """Container for Google Ads API credentials sourced from env vars."""

    def __init__(
        self,
        customer_id: str = "",
        developer_token: str = "",
        access_token: str = "",
        login_customer_id: str = "",
    ) -> None:
        self.customer_id = customer_id or os.environ.get("GOOGLE_ADS_CUSTOMER_ID", "")
        self.developer_token = developer_token or os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN", "")
        self.access_token = access_token or os.environ.get("GOOGLE_ADS_ACCESS_TOKEN", "")
        self.login_customer_id = login_customer_id or os.environ.get(
            "GOOGLE_ADS_LOGIN_CUSTOMER_ID", ""
        )

    def is_valid(self) -> bool:
        return bool(self.customer_id and self.developer_token and self.access_token)


class GoogleAdsMCPConnector:
    """
    MCP-style connector for Google Ads (read-only).

    Supports three query types:
    - query_yesterday_cost(): total cost for yesterday
    - query_campaign_breakdown(): cost/impression breakdown per campaign (last 7 days)
    - query_date_range(start, end): metrics for an arbitrary YYYY-MM-DD range
    """

    def __init__(
        self,
        credentials: GoogleAdsCredentials | None = None,
        api_version: str = API_VERSION,
        timeout: int = 30,
    ) -> None:
        self.credentials = credentials if credentials is not None else GoogleAdsCredentials()
        self.api_version = api_version
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {
            "Authorization": f"Bearer {self.credentials.access_token}",
            "developer-token": self.credentials.developer_token,
            "Content-Type": "application/json",
        }
        if self.credentials.login_customer_id:
            headers["login-customer-id"] = self.credentials.login_customer_id
        return headers

    @staticmethod
    def _count_rows(payload: Any) -> int:
        if isinstance(payload, list):
            return sum(
                len(item.get("results", [])) if isinstance(item, dict) else 0
                for item in payload
            )
        if isinstance(payload, dict):
            return len(payload.get("results", []))
        return 0

    def _search(self, gaql_query: str) -> dict[str, Any]:
        """Execute a GAQL search stream query. Returns a result dict."""
        if not self.credentials.is_valid():
            return {
                "ok": False,
                "error": "Missing Google Ads credentials. Set GOOGLE_ADS_CUSTOMER_ID, "
                         "GOOGLE_ADS_DEVELOPER_TOKEN and GOOGLE_ADS_ACCESS_TOKEN.",
                "rows": 0,
                "data": [],
                "latency_ms": 0,
            }

        endpoint = (
            f"{BASE_URL}/{self.api_version}/customers/"
            f"{self.credentials.customer_id}/googleAds:searchStream"
        )
        req = urllib.request.Request(
            endpoint,
            data=json.dumps({"query": gaql_query}).encode("utf-8"),
            headers=self._build_headers(),
            method="POST",
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                latency_ms = int((time.perf_counter() - started) * 1000)
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw else []
                rows = self._count_rows(parsed)
                return {"ok": True, "rows": rows, "data": parsed, "latency_ms": latency_ms}
        except urllib.error.HTTPError as err:
            latency_ms = int((time.perf_counter() - started) * 1000)
            body = err.read().decode("utf-8", errors="ignore")
            if err.code in (401, 403):
                raise InvalidTokenError(
                    f"Google Ads token invalid or unauthorised (HTTP {err.code}): {body}"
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
        """Return total cost_micros for yesterday across all campaigns."""
        yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        gaql = (
            "SELECT campaign.id, campaign.name, metrics.cost_micros "
            f"FROM campaign WHERE segments.date = '{yesterday}' LIMIT 1000"
        )
        result = self._search(gaql)
        result["query_type"] = "yesterday_cost"
        result["date"] = yesterday
        return result

    def query_campaign_breakdown(self) -> dict[str, Any]:
        """Return impressions/clicks/cost breakdown per campaign for the last 7 days."""
        gaql = (
            "SELECT campaign.id, campaign.name, campaign.status, "
            "metrics.impressions, metrics.clicks, metrics.cost_micros "
            "FROM campaign WHERE segments.date DURING LAST_7_DAYS "
            "ORDER BY metrics.cost_micros DESC LIMIT 50"
        )
        result = self._search(gaql)
        result["query_type"] = "campaign_breakdown"
        return result

    def query_date_range(self, start_date: str, end_date: str) -> dict[str, Any]:
        """
        Return campaign metrics for an arbitrary date range.

        Args:
            start_date: ISO date string YYYY-MM-DD (inclusive)
            end_date:   ISO date string YYYY-MM-DD (inclusive)
        """
        gaql = (
            "SELECT campaign.id, campaign.name, "
            "metrics.impressions, metrics.clicks, metrics.cost_micros "
            f"FROM campaign WHERE segments.date BETWEEN '{start_date}' AND '{end_date}' "
            "ORDER BY segments.date DESC LIMIT 100"
        )
        result = self._search(gaql)
        result["query_type"] = "date_range"
        result["start_date"] = start_date
        result["end_date"] = end_date
        return result
