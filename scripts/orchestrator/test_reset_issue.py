import unittest

from scripts.orchestrator import reset_issue


class ResetIssueHelpersTest(unittest.TestCase):
    def test_extract_state_labels(self):
        labels = ["V:infra", "S:in-progress", "R:low", "S:blocked"]
        self.assertEqual(reset_issue.extract_state_labels(labels), ["S:in-progress", "S:blocked"])

    def test_parse_feature_branches(self):
        output = "  feat/7-add-reset\n* feat/7-fix-state\n  feat/8-other\n"
        self.assertEqual(
            reset_issue.parse_feature_branches(output, 7),
            ["feat/7-add-reset", "feat/7-fix-state"],
        )


if __name__ == "__main__":
    unittest.main()
