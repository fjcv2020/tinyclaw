from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts.orchestrator.autonomous_noc import run_step


class AutonomousNocTests(unittest.TestCase):
    @patch("scripts.orchestrator.autonomous_noc.subprocess.run")
    def test_run_step_accepts_custom_ok_codes(self, run_mock) -> None:
        run_mock.return_value = SimpleNamespace(returncode=2, stdout="x", stderr="")
        payload = run_step("canary_score", ["python3", "x.py"], {}, allow_fail=False, ok_codes={0, 2})
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["exit_code"], 2)

    @patch("scripts.orchestrator.autonomous_noc.subprocess.run")
    def test_run_step_raises_on_unexpected_exit(self, run_mock) -> None:
        run_mock.return_value = SimpleNamespace(returncode=3, stdout="", stderr="err")
        with self.assertRaises(RuntimeError):
            run_step("planner", ["python3", "x.py"], {}, allow_fail=False, ok_codes={0})

    @patch("scripts.orchestrator.autonomous_noc._run_capture")
    def test_resolve_github_context_falls_back_to_git_and_gh_auth(self, run_capture_mock) -> None:
        from scripts.orchestrator.autonomous_noc import resolve_github_context

        run_capture_mock.side_effect = [
            SimpleNamespace(returncode=0, stdout="https://github.com/foo/bar.git\n", stderr=""),
            SimpleNamespace(returncode=0, stdout="gho_testtoken\n", stderr=""),
        ]
        out = resolve_github_context({})
        self.assertEqual(out["GITHUB_REPOSITORY"], "foo/bar")
        self.assertEqual(out["GITHUB_TOKEN"], "gho_testtoken")
        self.assertEqual(out["GH_TOKEN"], "gho_testtoken")


if __name__ == "__main__":
    unittest.main()
