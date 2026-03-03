import unittest
import sys
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

from planner_loop import apply_guardrails


class PlannerLoopTest(unittest.TestCase):
    def test_apply_guardrails_caps_by_vertical(self):
        payload = {
            "items": [
                {"title": "a", "vertical": "V:agents", "risk": "R:low"},
                {"title": "b", "vertical": "V:agents", "risk": "R:low"},
                {"title": "c", "vertical": "V:agents", "risk": "R:low"},
            ]
        }
        out = apply_guardrails(payload, max_total=10, per_vertical_cap=2, allow_high_ready=False)
        self.assertEqual(out["count"], 2)

    def test_apply_guardrails_marks_high_risk(self):
        payload = {
            "items": [
                {"title": "a", "vertical": "V:infra", "risk": "R:high"},
            ]
        }
        out = apply_guardrails(payload, max_total=10, per_vertical_cap=2, allow_high_ready=False)
        self.assertTrue(out["items"][0].get("planner_requires_manual_gate"))


if __name__ == "__main__":
    unittest.main()
