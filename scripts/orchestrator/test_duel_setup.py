import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.orchestrator import duel_setup


class DuelSetupTest(unittest.TestCase):
    def test_build_branch_name_uses_expected_format(self):
        stamp = datetime(2026, 3, 2, 9, 7, 5, tzinfo=timezone.utc)
        self.assertEqual(
            duel_setup.build_branch_name("metaos", stamp),
            "bench/metaos-ads-dual-20260302-090705",
        )

    def test_build_clone_paths_uses_parent_directory(self):
        root = Path("/tmp/MetaOS")
        parent = Path("/tmp")
        paths = duel_setup.build_clone_paths(root, parent)
        self.assertEqual(paths["metaos"], Path("/tmp/MetaOS_bench_metaos"))
        self.assertEqual(paths["composio"], Path("/tmp/MetaOS_bench_composio"))


if __name__ == "__main__":
    unittest.main()
