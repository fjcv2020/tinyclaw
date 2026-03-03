import unittest
import sys
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

from worker_loop import normalize_payload, infer_failure_reason


class WorkerLoopAutonomyTest(unittest.TestCase):
    def test_normalize_payload_migrates_schema(self):
        payload = {"schema_version": "1.0", "issue_number": 12}
        out = normalize_payload(payload)
        self.assertEqual(out["schema_version"], "1.1")
        self.assertEqual(out["execution_lane"], "metaos")

    def test_infer_failure_reason_verify(self):
        reason = infer_failure_reason(3, "worktree")
        self.assertIn("verify", reason)


if __name__ == "__main__":
    unittest.main()
