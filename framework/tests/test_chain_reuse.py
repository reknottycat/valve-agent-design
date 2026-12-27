"""Run the public fixture in isolation. CI never fetches or starts a provider."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


class ChainReuse(unittest.TestCase):
    def test_public_cli_trial(self):
        script = Path(__file__).with_name("chain_trial") / "trial.py"
        sentinel = "synthetic-parent-only"
        result = subprocess.run(
            [sys.executable, "-IB", str(script)], capture_output=True, text=True,
            env={"TRIAL_CANARY": sentinel, **{k: os.environ[k] for k in ("SystemRoot", "TMPDIR")
                                            if k in os.environ}}, timeout=60)
        self.assertNotIn(sentinel, result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TRIAL_OK", result.stdout)
        print(result.stdout, flush=True)
