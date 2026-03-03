#!/usr/bin/env python3
"""
unified_skill.py

Unified MCP Ads Skill — wraps Google Ads + Meta Ads connectors into a single
interface for data extraction and analytical queries.

Supported queries
-----------------
- yesterday_cost    : total spend/cost for yesterday from both platforms
- campaign_breakdown: per-campaign impressions/clicks/cost for last 7 days
- date_range        : metrics for an arbitrary YYYY-MM-DD range

Error handling
--------------
Invalid tokens raise InvalidTokenError from each connector. The unified skill
catches them and returns a structured error result rather than crashing.

Usage
-----
  from benchmarks.mcp_ads_pro.unified_skill import AdsUnifiedSkill

  skill = AdsUnifiedSkill()
  result = skill.run("yesterday_cost")
  result = skill.run("campaign_breakdown")
  result = skill.run("date_range", start_date="2026-02-01", end_date="2026-02-28")
"""
from __future__ import annotations

import time
from typing import Any

from benchmarks.mcp_ads_pro.mcp_google_ads import (
    GoogleAdsCredentials,
    GoogleAdsMCPConnector,
    InvalidTokenError as GoogleInvalidTokenError,
)
from benchmarks.mcp_ads_pro.mcp_meta_ads import (
    MetaAdsCredentials,
    MetaAdsMCPConnector,
    InvalidTokenError as MetaInvalidTokenError,
)

SUPPORTED_QUERIES = frozenset({"yesterday_cost", "campaign_breakdown", "date_range"})


class AdsUnifiedSkill:
    """
    Unified skill wrapping Google Ads + Meta Ads MCP connectors.

    Parameters
    ----------
    google_creds : GoogleAdsCredentials | None
        If None, credentials are read from environment variables.
    meta_creds : MetaAdsCredentials | None
        If None, credentials are read from environment variables.
    """

    def __init__(
        self,
        google_creds: GoogleAdsCredentials | None = None,
        meta_creds: MetaAdsCredentials | None = None,
    ) -> None:
        self._google = GoogleAdsMCPConnector(credentials=google_creds)
        self._meta = MetaAdsMCPConnector(credentials=meta_creds)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_call(fn, *args, platform: str, **kwargs) -> dict[str, Any]:
        """
        Call fn(*args, **kwargs) and catch InvalidTokenError gracefully.
        Returns the result dict, adding platform metadata.
        """
        started = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
        except (GoogleInvalidTokenError, MetaInvalidTokenError) as exc:
            result = {
                "ok": False,
                "error": f"invalid_token: {exc}",
                "rows": 0,
                "data": [],
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        except Exception as exc:  # noqa: BLE001
            result = {
                "ok": False,
                "error": str(exc),
                "rows": 0,
                "data": [],
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        result["platform"] = platform
        return result

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self, query: str, **kwargs: Any) -> dict[str, Any]:
        """
        Execute a named query across both ad platforms.

        Parameters
        ----------
        query : str
            One of 'yesterday_cost', 'campaign_breakdown', 'date_range'.
        **kwargs
            For 'date_range': start_date (YYYY-MM-DD), end_date (YYYY-MM-DD).

        Returns
        -------
        dict with keys:
          query, google_ads, meta_ads, ok, total_rows, elapsed_ms
        """
        if query not in SUPPORTED_QUERIES:
            return {
                "ok": False,
                "error": f"unsupported query '{query}'. Supported: {sorted(SUPPORTED_QUERIES)}",
                "query": query,
                "google_ads": None,
                "meta_ads": None,
                "total_rows": 0,
                "elapsed_ms": 0,
            }

        wall_start = time.perf_counter()

        if query == "yesterday_cost":
            google_result = self._safe_call(
                self._google.query_yesterday_cost, platform="google_ads"
            )
            meta_result = self._safe_call(
                self._meta.query_yesterday_cost, platform="meta_ads"
            )

        elif query == "campaign_breakdown":
            google_result = self._safe_call(
                self._google.query_campaign_breakdown, platform="google_ads"
            )
            meta_result = self._safe_call(
                self._meta.query_campaign_breakdown, platform="meta_ads"
            )

        else:  # date_range
            start_date = kwargs.get("start_date", "")
            end_date = kwargs.get("end_date", "")
            if not start_date or not end_date:
                return {
                    "ok": False,
                    "error": "date_range query requires start_date and end_date kwargs (YYYY-MM-DD).",
                    "query": query,
                    "google_ads": None,
                    "meta_ads": None,
                    "total_rows": 0,
                    "elapsed_ms": 0,
                }
            google_result = self._safe_call(
                self._google.query_date_range, start_date, end_date, platform="google_ads"
            )
            meta_result = self._safe_call(
                self._meta.query_date_range, start_date, end_date, platform="meta_ads"
            )

        elapsed_ms = int((time.perf_counter() - wall_start) * 1000)
        total_rows = (google_result.get("rows") or 0) + (meta_result.get("rows") or 0)
        ok = bool(google_result.get("ok")) or bool(meta_result.get("ok"))

        return {
            "query": query,
            "ok": ok,
            "google_ads": google_result,
            "meta_ads": meta_result,
            "total_rows": total_rows,
            "elapsed_ms": elapsed_ms,
        }
