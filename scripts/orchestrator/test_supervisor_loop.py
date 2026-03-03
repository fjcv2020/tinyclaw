import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from scripts.orchestrator import supervisor_loop


class SupervisorLoopTest(unittest.TestCase):
    def test_max_retry_count_parses_markers(self):
        comments = [
            {"body": "<!-- metaos-supervisor-retry:1 -->"},
            {"body": "hello"},
            {"body": "<!-- metaos-supervisor-retry:2 -->"},
        ]
        self.assertEqual(supervisor_loop.max_retry_count(comments), 2)

    def test_choose_next_engine_rotates(self):
        seq = ["codex", "claude", "copilot"]
        self.assertEqual(supervisor_loop.choose_next_engine(seq, 0), "codex")
        self.assertEqual(supervisor_loop.choose_next_engine(seq, 1), "claude")
        self.assertEqual(supervisor_loop.choose_next_engine(seq, 2), "copilot")
        self.assertEqual(supervisor_loop.choose_next_engine(seq, 3), "codex")

    def test_max_stalled_rescue_count_parses_markers(self):
        comments = [
            {"body": "<!-- metaos-supervisor-stalled-rescue:1 -->"},
            {"body": "hello"},
            {"body": "<!-- metaos-supervisor-stalled-rescue:2 -->"},
        ]
        self.assertEqual(supervisor_loop.max_stalled_rescue_count(comments), 2)

    def test_checks_are_green_requires_completed_success_like_conclusion(self):
        self.assertTrue(
            supervisor_loop.checks_are_green(
                [
                    {"status": "completed", "conclusion": "success"},
                    {"status": "completed", "conclusion": "neutral"},
                ]
            )
        )
        self.assertFalse(
            supervisor_loop.checks_are_green(
                [
                    {"status": "completed", "conclusion": "success"},
                    {"status": "completed", "conclusion": "failure"},
                ]
            )
        )

    def test_recently_marked_pr_stuck_detects_window(self):
        now = datetime.now(timezone.utc)
        comments = [
            {
                "body": "<!-- metaos-supervisor-pr-stuck -->",
                "created_at": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
            }
        ]
        self.assertTrue(supervisor_loop.recently_marked_pr_stuck(comments, window_minutes=60))

    def test_recently_marked_pr_stuck_false_when_old(self):
        now = datetime.now(timezone.utc)
        comments = [
            {
                "body": "<!-- metaos-supervisor-pr-stuck -->",
                "created_at": (now - timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
            }
        ]
        self.assertFalse(supervisor_loop.recently_marked_pr_stuck(comments, window_minutes=60))

    def test_build_config_uses_defaults_when_env_values_blank(self):
        env = {
            "GITHUB_REPOSITORY": "owner/repo",
            "GITHUB_TOKEN": "token",
            "SUPERVISOR_QUEUED_STALE_MIN": "",
            "SUPERVISOR_IN_PROGRESS_STALE_MIN": "",
            "SUPERVISOR_PR_STALE_MIN": "",
            "SUPERVISOR_MAX_RETRIES": "",
            "SUPERVISOR_ENGINE_SEQUENCE": "",
        }
        with patch.dict("os.environ", env, clear=True):
            config = supervisor_loop.build_config()
        self.assertEqual(config.queued_stale_min, 20)
        self.assertEqual(config.in_progress_stale_min, 35)
        self.assertEqual(config.stalled_stale_min, 45)
        self.assertEqual(config.pr_stale_min, 25)
        self.assertEqual(config.max_retries, 2)
        self.assertEqual(config.max_stalled_rescues, 2)
        self.assertEqual(config.engine_sequence, ["codex", "claude", "copilot"])
        self.assertTrue(config.enable_draft_promotion)

    @patch("scripts.orchestrator.supervisor_loop.detect_token_from_gh_auth")
    @patch("scripts.orchestrator.supervisor_loop.detect_repo_from_git")
    def test_build_config_falls_back_to_detected_repo_and_token(self, detect_repo_mock, detect_token_mock):
        detect_repo_mock.return_value = "foo/bar"
        detect_token_mock.return_value = "gho_token"
        with patch.dict("os.environ", {}, clear=True):
            config = supervisor_loop.build_config()
        self.assertEqual(config.repo, "foo/bar")
        self.assertEqual(config.token, "gho_token")


if __name__ == "__main__":
    unittest.main()
