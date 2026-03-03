import unittest

from scripts.orchestrator import mcp_ads_pro_seed_issues


class McpAdsProSeedIssuesTest(unittest.TestCase):
    def test_render_issue_body_replaces_tokens(self):
        template = "__CONTENDER_ID__ __STACK__ __RUNNER__ __ROUND__"
        rendered = mcp_ads_pro_seed_issues.render_issue_body(
            template=template,
            contender_id="metaos_codex",
            stack="metaos",
            runner="codex",
            round_id="codex",
        )
        self.assertIn("metaos_codex", rendered)
        self.assertNotIn("__STACK__", rendered)

    def test_parse_issue_number_from_url(self):
        self.assertEqual(
            mcp_ads_pro_seed_issues.parse_issue_number_from_url(
                "https://github.com/acme/repo/issues/99"
            ),
            99,
        )


if __name__ == "__main__":
    unittest.main()

