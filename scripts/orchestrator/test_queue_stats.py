import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts.orchestrator import queue_stats


class QueueStatsTest(unittest.TestCase):
    def test_fetch_open_issues_calls_expected_gh_command(self):
        payload = '[{"number": 1, "labels": [{"name": "S:ready-for-agent"}]}]'
        with patch("scripts.orchestrator.queue_stats.run") as run_mock:
            run_mock.return_value.stdout = payload

            issues = queue_stats.fetch_open_issues()

        self.assertEqual(issues[0]["number"], 1)
        cmd = run_mock.call_args.args[0]
        self.assertEqual(cmd[:4], ["gh", "issue", "list", "--state"])
        self.assertIn("open", cmd)
        self.assertIn("--json", cmd)
        self.assertIn("number,labels", cmd)

    def test_count_states_counts_all_s_labels_and_keeps_required_defaults(self):
        issues = [
            {
                "number": 1,
                "labels": [{"name": "S:ready-for-agent"}, {"name": "V:infra"}],
            },
            {
                "number": 2,
                "labels": [{"name": "S:blocked"}, {"name": "S:in-review"}],
            },
        ]

        counts = queue_stats.count_states(issues)

        self.assertEqual(counts["S:ready-for-agent"], 1)
        self.assertEqual(counts["S:queued"], 0)
        self.assertEqual(counts["S:in-progress"], 0)
        self.assertEqual(counts["S:in-review"], 1)
        self.assertEqual(counts["S:stalled"], 0)
        self.assertEqual(counts["S:blocked"], 1)

    def test_main_prints_no_open_issues_message(self):
        with patch("scripts.orchestrator.queue_stats.fetch_open_issues", return_value=[]):
            with patch("sys.argv", ["queue_stats.py"]):
                stream = io.StringIO()
                with redirect_stdout(stream):
                    exit_code = queue_stats.main()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stream.getvalue().strip(), "[queue-stats] no open issues")

    def test_main_json_mode_prints_valid_json_counts(self):
        issues = [
            {
                "number": 3,
                "labels": [{"name": "S:in-progress"}, {"name": "R:low"}],
            }
        ]
        with patch("scripts.orchestrator.queue_stats.fetch_open_issues", return_value=issues):
            with patch("sys.argv", ["queue_stats.py", "--json"]):
                stream = io.StringIO()
                with redirect_stdout(stream):
                    exit_code = queue_stats.main()

        self.assertEqual(exit_code, 0)
        data = json.loads(stream.getvalue())
        self.assertEqual(data["S:ready-for-agent"], 0)
        self.assertEqual(data["S:queued"], 0)
        self.assertEqual(data["S:in-progress"], 1)
        self.assertEqual(data["S:in-review"], 0)
        self.assertEqual(data["S:stalled"], 0)


if __name__ == "__main__":
    unittest.main()
