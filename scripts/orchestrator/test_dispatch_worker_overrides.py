import unittest
import sys
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent
if str(ORCH_DIR) not in sys.path:
    sys.path.insert(0, str(ORCH_DIR))

import dispatch_worker  # noqa: E402


class DispatchWorkerOverrideTest(unittest.TestCase):
    def test_extract_benchmark_type(self):
        body = "Benchmark Type: `mcp_ads_pro`"
        self.assertEqual(dispatch_worker.extract_benchmark_type(body), "mcp_ads_pro")

    def test_extract_benchmark_runner(self):
        body = "Benchmark Runner: `codex`"
        self.assertEqual(dispatch_worker.extract_benchmark_runner(body), "codex")
        self.assertIsNone(dispatch_worker.extract_benchmark_runner("Benchmark Runner: `other`"))

    def test_override_agent_for_supported_benchmark(self):
        body = "Benchmark Type: `mcp_ads_pro`\nBenchmark Runner: `claude`"
        agent, model = dispatch_worker.maybe_override_agent_for_benchmark(body, "codex", "gpt-5.3-codex")
        self.assertEqual(agent, "claude")
        self.assertEqual(model, "claude-sonnet-4-6")

    def test_no_override_outside_benchmark(self):
        body = "Benchmark Type: `other`\nBenchmark Runner: `claude`"
        agent, model = dispatch_worker.maybe_override_agent_for_benchmark(body, "codex", "gpt-5.3-codex")
        self.assertEqual(agent, "codex")
        self.assertEqual(model, "gpt-5.3-codex")


if __name__ == "__main__":
    unittest.main()
