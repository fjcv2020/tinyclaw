import unittest
import sys
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

from score_candidates import build_candidates


class ScoreCandidatesTest(unittest.TestCase):
    def test_build_candidates_respects_max(self):
        signal = {
            "issues": [
                {"title": "Validación estricta Task Card antes de encolar"},
            ],
            "blocked_events": 4,
            "stalled_events": 3,
        }
        items = build_candidates(signal, max_candidates=5)
        self.assertLessEqual(len(items), 5)
        self.assertTrue(all("candidate_id" in item for item in items))

    def test_build_candidates_dedupes_titles(self):
        signal = {"issues": [], "blocked_events": 0, "stalled_events": 0}
        items = build_candidates(signal, max_candidates=100)
        titles = [item.get("title", "") for item in items]
        self.assertEqual(len(titles), len(set(titles)))


if __name__ == "__main__":
    unittest.main()
