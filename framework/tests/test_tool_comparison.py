"""Exercise the same offline entry point as the discovery skill with synthetic data."""

from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "tool_comparison.py"


class ToolComparison(unittest.TestCase):
    def screen(self, *metrics, jobs="4", wall="3", uncertainty="1"):
        return subprocess.run(
            [sys.executable, "-IB", str(SCRIPT), "--setup-s", "0", "12",
             "--wall-s", "8", wall, "--jobs", jobs, "--uncertainty-s", uncertainty, *metrics],
            capture_output=True, text=True, check=False,
        )

    def test_setup_can_reverse_the_per_job_ranking(self):
        metrics = ("--error", "peak", "0.01", "le", "0.01")
        once = self.screen(*metrics, jobs="1")
        self.assertEqual(once.returncode, 1)
        self.assertIn("SLOWER", once.stdout)
        batch = self.screen(*metrics)
        self.assertEqual(batch.returncode, 0)
        self.assertIn("FASTER_REVIEW baseline_s=32 candidate_s=24 saved_s=8", batch.stdout)

    def test_strict_limit_rejects_equality(self):
        result = self.screen("--error", "peak", "0.01", "lt", "0.01")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip(), "OVER_LIMIT peak")

    def test_indistinguishable_times_do_not_win(self):
        result = self.screen("--error", "peak", "0", "le", "0", uncertainty="8")
        self.assertEqual(result.returncode, 1)
        self.assertIn("UNRESOLVED", result.stdout)

    def test_one_failed_observation_prevents_ranking(self):
        result = self.screen("--error", "peak", "0", "le", "0", "--error", "phase", "0.11", "lt", "0.1")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip(), "OVER_LIMIT phase")

    def test_bad_or_missing_measurements_are_not_evidence(self):
        valid = ("--error", "peak", "0", "le", "1")
        for metrics, opts in (
            ((), {}), (valid + valid, {}), (("--error", "x", "NaN", "lt", "1"), {}),
            (("--error", "x", "-1", "lt", "1"), {}), (valid, {"jobs": "0"}),
            (("--error", "x", "0", "unknown", "1"), {}), (valid, {"wall": "1e-40"}),
            (valid, {"uncertainty": "-1"}), (valid, {"wall": "0"}), (valid, {"wall": "inf"}),
        ):
            with self.subTest(metrics=metrics, opts=opts):
                result = self.screen(*metrics, **opts)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
