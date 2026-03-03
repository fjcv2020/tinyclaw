import unittest

from scripts.orchestrator import duel_seed_issues


class DuelSeedIssuesTest(unittest.TestCase):
    def test_render_issue_body_adds_engine_marker(self):
        template = "# Task\nBody"
        rendered = duel_seed_issues.render_issue_body(template, "metaos", "exp-2026w10")
        self.assertIn("Benchmark Engine: `metaos`", rendered)
        self.assertIn("Benchmark Cohort: `exp-2026w10`", rendered)

    def test_parse_issue_number_from_url(self):
        self.assertEqual(
            duel_seed_issues.parse_issue_number_from_url("https://github.com/acme/repo/issues/42"),
            42,
        )


if __name__ == "__main__":
    unittest.main()
