import io
import unittest
from contextlib import redirect_stdout

from scripts.orchestrator import live_demo


class LiveDemoTest(unittest.TestCase):
    def test_main_prints_exact_ok_message(self):
        stream = io.StringIO()
        with redirect_stdout(stream):
            exit_code = live_demo.main()

        self.assertEqual(exit_code, 0)
        self.assertEqual(stream.getvalue().strip(), "[live-demo] ok")


if __name__ == "__main__":
    unittest.main()
