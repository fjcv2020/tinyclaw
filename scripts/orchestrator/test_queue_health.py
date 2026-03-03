import unittest
import sys
from pathlib import Path
from unittest.mock import patch

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

import queue_health


class QueueHealthTest(unittest.TestCase):
    @patch("queue_health.stale_lock_files")
    @patch("queue_health.count_jobs")
    def test_build_report_healthy(self, count_jobs, stale_lock_files):
        count_jobs.side_effect = [2, 1, 0, 5]
        stale_lock_files.return_value = []
        report, healthy = queue_health.build_report(stale_lock_seconds=100, max_running_jobs=10)
        self.assertTrue(healthy)
        self.assertEqual(report["queued_jobs"], 2)
        self.assertEqual(report["running_jobs"], 1)


if __name__ == "__main__":
    unittest.main()
