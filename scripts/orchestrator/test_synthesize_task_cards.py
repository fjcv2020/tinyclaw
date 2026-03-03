import unittest
import sys
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

from synthesize_task_cards import synthesize


class SynthesizeTaskCardsTest(unittest.TestCase):
    def test_synthesize_adds_required_fields(self):
        candidates = [
            {
                "id": "TXX",
                "candidate_id": "cand-123",
                "title": "Demo task",
                "vertical": "V:agents",
                "risk": "R:low",
                "lane": "metaos",
                "score": 91.0,
                "source": "test",
                "scope": ["scripts/orchestrator/demo.py"],
            }
        ]
        items = synthesize(candidates, max_issues=1)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["execution_lane"], "metaos")
        self.assertIn("## Task Card", item["body"])
        self.assertEqual(len(item["ac"]), 3)
        self.assertGreaterEqual(len(item["dod"]), 2)


if __name__ == "__main__":
    unittest.main()
