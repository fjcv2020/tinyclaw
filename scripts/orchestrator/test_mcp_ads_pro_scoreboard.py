import unittest

from scripts.orchestrator import mcp_ads_pro_scoreboard


class McpAdsProScoreboardTest(unittest.TestCase):
    def test_compute_score(self):
        checks = {
            key: True
            for key in mcp_ads_pro_scoreboard.WEIGHTS
        }
        self.assertEqual(mcp_ads_pro_scoreboard.compute_score(checks), 100)

    def test_validate_submission_missing_fields(self):
        payload = {"contender_id": "metaos_codex"}
        errors = mcp_ads_pro_scoreboard.validate_submission(payload)
        self.assertTrue(errors)

    def test_validate_submission_rejects_bad_pr_format(self):
        payload = {
            "contender_id": "metaos_codex",
            "stack": "metaos",
            "runner": "codex",
            "completed_at_utc": "2026-03-02T20:45:59Z",
            "pr_url": "not-a-url",
            "verify_pass": True,
            "google_ads_ok": True,
            "meta_ads_ok": True,
            "checks": {key: True for key in mcp_ads_pro_scoreboard.WEIGHTS},
        }
        errors = mcp_ads_pro_scoreboard.validate_submission(payload)
        self.assertIn("pr_url invalid format", errors)

    def test_validate_submission_rejects_placeholder_pr(self):
        payload = {
            "contender_id": "metaos_claude",
            "stack": "metaos",
            "runner": "claude",
            "completed_at_utc": "2026-03-02T20:46:29Z",
            "pr_url": "https://github.com/placeholder/MetaOS/pull/32",
            "verify_pass": True,
            "google_ads_ok": True,
            "meta_ads_ok": True,
            "checks": {key: True for key in mcp_ads_pro_scoreboard.WEIGHTS},
        }
        errors = mcp_ads_pro_scoreboard.validate_submission(payload)
        self.assertIn("pr_url placeholder not allowed", errors)

    def test_validate_submission_rejects_nonexistent_pr(self):
        payload = {
            "contender_id": "composio_claude",
            "stack": "composio",
            "runner": "claude",
            "completed_at_utc": "2026-03-02T20:46:29Z",
            "pr_url": "https://github.com/fjcv2020/MetaOS/pull/999999",
            "verify_pass": True,
            "google_ads_ok": True,
            "meta_ads_ok": True,
            "checks": {key: True for key in mcp_ads_pro_scoreboard.WEIGHTS},
        }

        def fake_checker(_pr_url):
            return (False, "pr_url not found in GitHub")

        errors = mcp_ads_pro_scoreboard.validate_submission(payload, pr_exists_checker=fake_checker)
        self.assertIn("pr_url not found in GitHub", errors)

    def test_pick_winner(self):
        rows = [
            {
                "contender_id": "a",
                "eligible": True,
                "quality_score": 90,
                "completed_at_epoch": 100,
            },
            {
                "contender_id": "b",
                "eligible": True,
                "quality_score": 90,
                "completed_at_epoch": 90,
            },
        ]
        winner = mcp_ads_pro_scoreboard.pick_winner(rows)
        self.assertEqual(winner["contender_id"], "b")

    def test_find_missing_contenders(self):
        rows = [
            {"contender_id": "metaos_codex"},
            {"contender_id": "composio_codex"},
            {"contender_id": "metaos_claude"},
        ]
        missing = mcp_ads_pro_scoreboard.find_missing_contenders(rows)
        self.assertEqual(missing, ["composio_claude"])

    def test_validate_submission_rejects_future_timestamp(self):
        payload = {
            "contender_id": "composio_codex",
            "stack": "composio",
            "runner": "codex",
            "completed_at_utc": "2099-01-01T00:00:00Z",
            "pr_url": "https://github.com/fjcv2020/MetaOS/pull/35",
            "verify_pass": True,
            "google_ads_ok": True,
            "meta_ads_ok": True,
            "checks": {key: True for key in mcp_ads_pro_scoreboard.WEIGHTS},
        }
        errors = mcp_ads_pro_scoreboard.validate_submission(payload)
        self.assertIn("completed_at_utc cannot be in the future", errors)

    def test_validate_submission_rejects_stack_runner_mismatch(self):
        payload = {
            "contender_id": "metaos_codex",
            "stack": "composio",
            "runner": "codex",
            "completed_at_utc": "2026-03-02T20:45:59Z",
            "pr_url": "https://github.com/fjcv2020/MetaOS/pull/34",
            "verify_pass": True,
            "google_ads_ok": True,
            "meta_ads_ok": True,
            "checks": {key: True for key in mcp_ads_pro_scoreboard.WEIGHTS},
        }
        errors = mcp_ads_pro_scoreboard.validate_submission(payload)
        self.assertIn("stack/runner mismatch for contender_id", errors)


if __name__ == "__main__":
    unittest.main()
