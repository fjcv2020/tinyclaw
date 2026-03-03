import unittest
from pathlib import Path

from scripts.orchestrator import duel_execute


class DuelExecuteTest(unittest.TestCase):
    def test_build_probe_command_includes_engine_and_script(self):
        cmd = duel_execute.build_probe_command("metaos")
        self.assertEqual(cmd[0], "python3")
        self.assertIn("scripts/orchestrator/ads_dual_probe.py", cmd)
        self.assertIn("--engine", cmd)
        self.assertIn("metaos", cmd)

    def test_default_clone_paths(self):
        paths = duel_execute.default_clone_paths(Path("/tmp/MetaOS"))
        self.assertEqual(paths["metaos"], Path("/tmp/MetaOS_bench_metaos"))
        self.assertEqual(paths["composio"], Path("/tmp/MetaOS_bench_composio"))


if __name__ == "__main__":
    unittest.main()
