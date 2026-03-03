import json
import tempfile
import unittest
from pathlib import Path

from scripts.orchestrator import duel_scoreboard


def write_demo(path: Path, ok_google: bool, ok_meta: bool) -> None:
    payload = {
        "engine": "metaos",
        "timestamp_utc": "2026-03-02T09:30:00Z",
        "google_ads_ok": ok_google,
        "meta_ads_ok": ok_meta,
        "queries": {"google_ads": "x", "meta_ads": "y"},
        "latency_ms": {"google_ads": 120, "meta_ads": 140, "total": 260},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


class DuelScoreboardTest(unittest.TestCase):
    def test_pick_winner_prefers_first_complete_valid_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            a_demo = tmp_path / "a_demo.json"
            b_demo = tmp_path / "b_demo.json"
            write_demo(a_demo, True, True)
            write_demo(b_demo, True, True)

            finishes = [
                {
                    "engine": "composio",
                    "verify_pass": True,
                    "reconciliation_pass": True,
                    "pr_url": "https://example.com/pr/2",
                    "completed_at_utc": "2026-03-02T09:40:00Z",
                    "demo_path": str(b_demo),
                },
                {
                    "engine": "metaos",
                    "verify_pass": True,
                    "reconciliation_pass": True,
                    "pr_url": "https://example.com/pr/1",
                    "completed_at_utc": "2026-03-02T09:35:00Z",
                    "demo_path": str(a_demo),
                },
            ]

            winner = duel_scoreboard.pick_winner(finishes)
            self.assertEqual(winner["engine"], "metaos")

    def test_pick_winner_returns_none_if_no_complete_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            demo = tmp_path / "demo.json"
            write_demo(demo, False, True)

            finishes = [
                {
                    "engine": "metaos",
                    "verify_pass": True,
                    "reconciliation_pass": False,
                    "pr_url": "https://example.com/pr/1",
                    "completed_at_utc": "2026-03-02T09:35:00Z",
                    "demo_path": str(demo),
                }
            ]
            self.assertIsNone(duel_scoreboard.pick_winner(finishes))

    def test_pick_fallback_winner_uses_completion_score_then_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            metaos_demo = tmp_path / "metaos_demo.json"
            composio_demo = tmp_path / "composio_demo.json"
            write_demo(metaos_demo, False, False)
            write_demo(composio_demo, False, True)

            finishes = [
                {
                    "engine": "metaos",
                    "verify_pass": True,
                    "reconciliation_pass": False,
                    "pr_url": "https://example.com/pr/10",
                    "completed_at_utc": "2026-03-02T09:35:00Z",
                    "demo_path": str(metaos_demo),
                },
                {
                    "engine": "composio",
                    "verify_pass": True,
                    "reconciliation_pass": False,
                    "pr_url": "https://example.com/pr/20",
                    "completed_at_utc": "2026-03-02T09:40:00Z",
                    "demo_path": str(composio_demo),
                },
            ]

            winner = duel_scoreboard.pick_fallback_winner(finishes)
            self.assertIsNotNone(winner)
            self.assertEqual(winner["engine"], "composio")
            self.assertGreater(winner["completion_score"], 0)


if __name__ == "__main__":
    unittest.main()
