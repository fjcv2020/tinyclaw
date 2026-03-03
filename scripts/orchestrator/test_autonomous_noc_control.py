from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.orchestrator import autonomous_noc_control as control


class AutonomousNocControlTests(unittest.TestCase):
    def test_heartbeat_age_missing_returns_minus_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hb = Path(tmp) / "heartbeat.json"
            with patch.object(control, "HEARTBEAT_FILE", hb):
                self.assertEqual(control.heartbeat_age_seconds(), -1)

    def test_queue_counts_reads_nested_json_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / ".metaos" / "jobs"
            for rel in [
                ("queued", "V_agents", "1.json"),
                ("queued", "V_infra", "2.json"),
                ("running", "V_agents", "3.json"),
                ("done", "V_agents", "4.json"),
                ("failed", "V_agents", "5.json"),
            ]:
                path = root / rel[0] / rel[1]
                path.mkdir(parents=True, exist_ok=True)
                (path / rel[2]).write_text("{}", encoding="utf-8")

            previous = os.getcwd()
            os.chdir(tmp)
            try:
                counts = control.queue_counts()
            finally:
                os.chdir(previous)
            by_state = counts["by_state"]
            self.assertEqual(by_state["queued"], 2)
            self.assertEqual(by_state["running"], 1)
            self.assertEqual(by_state["done"], 1)
            self.assertEqual(by_state["failed"], 1)

    def test_watchdog_healthy_does_not_restart(self) -> None:
        with patch.object(control, "render_status", return_value={"daemon_running": True, "daemon_pid": 123, "heartbeat_age_sec": 12}):
            payload = control.watchdog(
                repo="fjcv2020/MetaOS",
                interval_sec=1800,
                fail_fast_after=5,
                max_stale_heartbeat_sec=300,
                planner_dry_run=False,
                worker_dry_run=False,
            )
        self.assertEqual(payload["status"], "healthy")
        self.assertEqual(payload["daemon_pid"], 123)


if __name__ == "__main__":
    unittest.main()
