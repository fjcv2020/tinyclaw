#!/usr/bin/env python3
"""
test_mcp_ads_pro_connectors.py

Unit tests for:
- GoogleAdsMCPConnector (mcp_google_ads.py)
- MetaAdsMCPConnector  (mcp_meta_ads.py)
- AdsUnifiedSkill      (unified_skill.py)

All tests run offline (no live credentials required).
"""
import unittest
from unittest.mock import MagicMock, patch
import json
import urllib.error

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
from benchmarks.mcp_ads_pro.unified_skill import AdsUnifiedSkill, SUPPORTED_QUERIES


# ---------------------------------------------------------------------------
# GoogleAdsCredentials
# ---------------------------------------------------------------------------

class TestGoogleAdsCredentials(unittest.TestCase):
    def test_is_valid_when_all_fields_set(self):
        creds = GoogleAdsCredentials(
            customer_id="123", developer_token="dev", access_token="tok"
        )
        self.assertTrue(creds.is_valid())

    def test_is_invalid_when_missing_access_token(self):
        creds = GoogleAdsCredentials(customer_id="123", developer_token="dev")
        self.assertFalse(creds.is_valid())

    def test_is_invalid_when_empty(self):
        creds = GoogleAdsCredentials()
        self.assertFalse(creds.is_valid())


# ---------------------------------------------------------------------------
# MetaAdsCredentials
# ---------------------------------------------------------------------------

class TestMetaAdsCredentials(unittest.TestCase):
    def test_is_valid_when_all_fields_set(self):
        creds = MetaAdsCredentials(ad_account_id="act_123", access_token="tok")
        self.assertTrue(creds.is_valid())

    def test_is_invalid_when_missing_token(self):
        creds = MetaAdsCredentials(ad_account_id="act_123")
        self.assertFalse(creds.is_valid())

    def test_normalised_account_id_adds_prefix(self):
        creds = MetaAdsCredentials(ad_account_id="123456", access_token="tok")
        self.assertEqual(creds.normalised_account_id(), "act_123456")

    def test_normalised_account_id_keeps_existing_prefix(self):
        creds = MetaAdsCredentials(ad_account_id="act_123456", access_token="tok")
        self.assertEqual(creds.normalised_account_id(), "act_123456")


# ---------------------------------------------------------------------------
# GoogleAdsMCPConnector — no-credentials guard
# ---------------------------------------------------------------------------

class TestGoogleAdsMCPConnectorNoCredentials(unittest.TestCase):
    def _connector(self):
        return GoogleAdsMCPConnector(credentials=GoogleAdsCredentials())

    def test_yesterday_cost_returns_error_when_no_creds(self):
        result = self._connector().query_yesterday_cost()
        self.assertFalse(result["ok"])
        self.assertIn("credentials", result["error"].lower())

    def test_campaign_breakdown_returns_error_when_no_creds(self):
        result = self._connector().query_campaign_breakdown()
        self.assertFalse(result["ok"])

    def test_date_range_returns_error_when_no_creds(self):
        result = self._connector().query_date_range("2026-01-01", "2026-01-31")
        self.assertFalse(result["ok"])

    def test_query_type_tag_present_even_on_error(self):
        result = self._connector().query_yesterday_cost()
        self.assertEqual(result.get("query_type"), "yesterday_cost")


# ---------------------------------------------------------------------------
# GoogleAdsMCPConnector — HTTP 401 raises InvalidTokenError
# ---------------------------------------------------------------------------

class TestGoogleAdsMCPConnectorInvalidToken(unittest.TestCase):
    def _connector(self):
        creds = GoogleAdsCredentials(
            customer_id="123", developer_token="dev", access_token="bad_tok"
        )
        return GoogleAdsMCPConnector(credentials=creds)

    def _http_error(self, code: int) -> urllib.error.HTTPError:
        err = urllib.error.HTTPError(
            url="https://example.com",
            code=code,
            msg="Unauthorized",
            hdrs={},  # type: ignore[arg-type]
            fp=MagicMock(read=MagicMock(return_value=b"token error")),
        )
        return err

    def test_raises_invalid_token_on_401(self):
        connector = self._connector()
        with patch("urllib.request.urlopen", side_effect=self._http_error(401)):
            with self.assertRaises(GoogleInvalidTokenError):
                connector.query_yesterday_cost()

    def test_raises_invalid_token_on_403(self):
        connector = self._connector()
        with patch("urllib.request.urlopen", side_effect=self._http_error(403)):
            with self.assertRaises(GoogleInvalidTokenError):
                connector.query_campaign_breakdown()

    def test_returns_error_dict_on_http_500(self):
        connector = self._connector()
        with patch("urllib.request.urlopen", side_effect=self._http_error(500)):
            result = connector.query_campaign_breakdown()
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 500)


# ---------------------------------------------------------------------------
# GoogleAdsMCPConnector — successful mocked response
# ---------------------------------------------------------------------------

class TestGoogleAdsMCPConnectorSuccess(unittest.TestCase):
    def _connector(self):
        creds = GoogleAdsCredentials(
            customer_id="123", developer_token="dev", access_token="valid"
        )
        return GoogleAdsMCPConnector(credentials=creds)

    def _mock_response(self, payload):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(payload).encode("utf-8")
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        return mock_resp

    def test_yesterday_cost_parses_rows(self):
        payload = {"results": [{"campaign": {"id": "1"}, "metrics": {"cost_micros": 5000}}]}
        with patch("urllib.request.urlopen", return_value=self._mock_response(payload)):
            result = self._connector().query_yesterday_cost()
        self.assertTrue(result["ok"])
        self.assertEqual(result["query_type"], "yesterday_cost")
        self.assertGreater(result["rows"], 0)

    def test_campaign_breakdown_parses_rows(self):
        payload = {"results": [{"campaign": {"id": "1"}}]}
        with patch("urllib.request.urlopen", return_value=self._mock_response(payload)):
            result = self._connector().query_campaign_breakdown()
        self.assertTrue(result["ok"])
        self.assertEqual(result["query_type"], "campaign_breakdown")

    def test_date_range_tags_start_end(self):
        payload = {"results": []}
        with patch("urllib.request.urlopen", return_value=self._mock_response(payload)):
            result = self._connector().query_date_range("2026-01-01", "2026-01-31")
        self.assertEqual(result["query_type"], "date_range")
        self.assertEqual(result["start_date"], "2026-01-01")
        self.assertEqual(result["end_date"], "2026-01-31")


# ---------------------------------------------------------------------------
# MetaAdsMCPConnector — no-credentials guard
# ---------------------------------------------------------------------------

class TestMetaAdsMCPConnectorNoCredentials(unittest.TestCase):
    def _connector(self):
        return MetaAdsMCPConnector(credentials=MetaAdsCredentials())

    def test_yesterday_cost_returns_error_when_no_creds(self):
        result = self._connector().query_yesterday_cost()
        self.assertFalse(result["ok"])
        self.assertIn("credentials", result["error"].lower())

    def test_campaign_breakdown_returns_error_when_no_creds(self):
        result = self._connector().query_campaign_breakdown()
        self.assertFalse(result["ok"])

    def test_date_range_returns_error_when_no_creds(self):
        result = self._connector().query_date_range("2026-01-01", "2026-01-31")
        self.assertFalse(result["ok"])

    def test_query_type_tag_present_even_on_error(self):
        result = self._connector().query_yesterday_cost()
        self.assertEqual(result.get("query_type"), "yesterday_cost")


# ---------------------------------------------------------------------------
# MetaAdsMCPConnector — invalid token handling
# ---------------------------------------------------------------------------

class TestMetaAdsMCPConnectorInvalidToken(unittest.TestCase):
    def _connector(self):
        creds = MetaAdsCredentials(ad_account_id="act_123", access_token="bad")
        return MetaAdsMCPConnector(credentials=creds)

    def _http_error(self, code: int, body: bytes = b"token error") -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            url="https://example.com",
            code=code,
            msg="Unauthorized",
            hdrs={},  # type: ignore[arg-type]
            fp=MagicMock(read=MagicMock(return_value=body)),
        )

    def test_raises_invalid_token_on_401(self):
        connector = self._connector()
        with patch("urllib.request.urlopen", side_effect=self._http_error(401)):
            with self.assertRaises(MetaInvalidTokenError):
                connector.query_yesterday_cost()

    def test_raises_invalid_token_on_403(self):
        connector = self._connector()
        with patch("urllib.request.urlopen", side_effect=self._http_error(403)):
            with self.assertRaises(MetaInvalidTokenError):
                connector.query_campaign_breakdown()

    def test_raises_invalid_token_on_400_with_code_190(self):
        connector = self._connector()
        body = b'{"error": {"code": 190, "message": "Invalid OAuth token"}}'
        with patch("urllib.request.urlopen", side_effect=self._http_error(400, body=body)):
            with self.assertRaises(MetaInvalidTokenError):
                connector.query_date_range("2026-01-01", "2026-01-31")

    def test_returns_error_dict_on_http_500(self):
        connector = self._connector()
        with patch("urllib.request.urlopen", side_effect=self._http_error(500)):
            result = connector.query_campaign_breakdown()
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 500)


# ---------------------------------------------------------------------------
# MetaAdsMCPConnector — successful mocked response
# ---------------------------------------------------------------------------

class TestMetaAdsMCPConnectorSuccess(unittest.TestCase):
    def _connector(self):
        creds = MetaAdsCredentials(ad_account_id="act_123", access_token="valid")
        return MetaAdsMCPConnector(credentials=creds)

    def _mock_response(self, payload):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(payload).encode("utf-8")
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        return mock_resp

    def test_yesterday_cost_parses_rows(self):
        payload = {"data": [{"campaign_id": "1", "spend": "12.50"}]}
        with patch("urllib.request.urlopen", return_value=self._mock_response(payload)):
            result = self._connector().query_yesterday_cost()
        self.assertTrue(result["ok"])
        self.assertEqual(result["query_type"], "yesterday_cost")
        self.assertEqual(result["rows"], 1)

    def test_campaign_breakdown_parses_rows(self):
        payload = {"data": [{"campaign_id": "1"}, {"campaign_id": "2"}]}
        with patch("urllib.request.urlopen", return_value=self._mock_response(payload)):
            result = self._connector().query_campaign_breakdown()
        self.assertTrue(result["ok"])
        self.assertEqual(result["rows"], 2)

    def test_date_range_tags_start_end(self):
        payload = {"data": []}
        with patch("urllib.request.urlopen", return_value=self._mock_response(payload)):
            result = self._connector().query_date_range("2026-02-01", "2026-02-28")
        self.assertEqual(result["query_type"], "date_range")
        self.assertEqual(result["start_date"], "2026-02-01")
        self.assertEqual(result["end_date"], "2026-02-28")


# ---------------------------------------------------------------------------
# AdsUnifiedSkill
# ---------------------------------------------------------------------------

class TestAdsUnifiedSkill(unittest.TestCase):
    def _skill_no_creds(self):
        return AdsUnifiedSkill(
            google_creds=GoogleAdsCredentials(),
            meta_creds=MetaAdsCredentials(),
        )

    def test_supported_queries_set(self):
        self.assertIn("yesterday_cost", SUPPORTED_QUERIES)
        self.assertIn("campaign_breakdown", SUPPORTED_QUERIES)
        self.assertIn("date_range", SUPPORTED_QUERIES)

    def test_unsupported_query_returns_error(self):
        skill = self._skill_no_creds()
        result = skill.run("invalid_query")
        self.assertFalse(result["ok"])
        self.assertIn("unsupported", result["error"])

    def test_yesterday_cost_no_creds_returns_structured_result(self):
        skill = self._skill_no_creds()
        result = skill.run("yesterday_cost")
        self.assertEqual(result["query"], "yesterday_cost")
        self.assertIn("google_ads", result)
        self.assertIn("meta_ads", result)
        self.assertIn("total_rows", result)
        self.assertIn("elapsed_ms", result)
        self.assertFalse(result["google_ads"]["ok"])
        self.assertFalse(result["meta_ads"]["ok"])

    def test_campaign_breakdown_no_creds_returns_structured_result(self):
        skill = self._skill_no_creds()
        result = skill.run("campaign_breakdown")
        self.assertEqual(result["query"], "campaign_breakdown")

    def test_date_range_missing_kwargs_returns_error(self):
        skill = self._skill_no_creds()
        result = skill.run("date_range")
        self.assertFalse(result["ok"])
        self.assertIn("start_date", result["error"])

    def test_date_range_with_dates_no_creds_returns_structured_result(self):
        skill = self._skill_no_creds()
        result = skill.run("date_range", start_date="2026-01-01", end_date="2026-01-31")
        self.assertEqual(result["query"], "date_range")
        self.assertIn("google_ads", result)
        self.assertIn("meta_ads", result)

    def test_invalid_token_caught_by_unified_skill(self):
        """InvalidTokenError from connectors must NOT propagate — captured in result."""
        creds_g = GoogleAdsCredentials(
            customer_id="123", developer_token="dev", access_token="bad"
        )
        creds_m = MetaAdsCredentials(ad_account_id="act_1", access_token="bad")
        skill = AdsUnifiedSkill(google_creds=creds_g, meta_creds=creds_m)

        err_401 = urllib.error.HTTPError(
            url="https://example.com",
            code=401,
            msg="Unauthorized",
            hdrs={},  # type: ignore[arg-type]
            fp=MagicMock(read=MagicMock(return_value=b"token error")),
        )
        with patch("urllib.request.urlopen", side_effect=err_401):
            result = skill.run("yesterday_cost")

        # Must NOT raise — structured error in sub-result
        self.assertFalse(result["google_ads"]["ok"])
        self.assertIn("invalid_token", result["google_ads"]["error"])
        self.assertFalse(result["meta_ads"]["ok"])

    def test_platform_tag_in_sub_results(self):
        skill = self._skill_no_creds()
        result = skill.run("yesterday_cost")
        self.assertEqual(result["google_ads"]["platform"], "google_ads")
        self.assertEqual(result["meta_ads"]["platform"], "meta_ads")


if __name__ == "__main__":
    unittest.main()
