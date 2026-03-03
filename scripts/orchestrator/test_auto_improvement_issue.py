from __future__ import annotations

import unittest

from scripts.orchestrator.auto_improvement_issue import summarize_failures, title_from_signature


class AutoImprovementIssueTests(unittest.TestCase):
    def test_summarize_failures_collects_only_actionable(self) -> None:
        summary = {
            "steps": [
                {"name": "planner_loop", "ok": True},
                {"name": "canary_score", "ok": False, "exit_code": 2, "stderr_tail": "promote false"},
                {"name": "supervisor_sweep", "ok": True, "skipped": True, "skip_reason": "missing token"},
            ]
        }
        actionable, notes = summarize_failures(summary)
        self.assertEqual(len(actionable), 1)
        self.assertIn("canary_score", actionable[0])
        self.assertTrue(any("skipped" in note for note in notes))

    def test_title_signature_is_stable_for_same_findings(self) -> None:
        actionable = ["`a` failed", "`b` failed"]
        one = title_from_signature(actionable)
        two = title_from_signature(list(reversed(actionable)))
        self.assertEqual(one, two)


if __name__ == "__main__":
    unittest.main()
