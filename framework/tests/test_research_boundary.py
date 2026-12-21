import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from research_boundary import action


class BoundaryTest(unittest.TestCase):
    def test_confirmed_jam(self):
        self.assertEqual(action("B", "failure", applicable=True)[0], "CORRECT")

    def test_forced_pose_is_not_a_confirmed_failure(self):
        for level in "CD":
            self.assertEqual(action(level, "failure", applicable=True)[0], "CHECK_REACHABILITY")
        self.assertEqual(action("B", "overlap", applicable=True)[0], "CHECK_REACHABILITY")

    def test_no_benefit_and_residual_risk_are_different(self):
        self.assertEqual(action("A", "met", applicable=True)[0], "STOP_OPTIMIZATION")
        self.assertEqual(action("A", "met", applicable=True, critical=True)[0], "HOLD_AFFECTED")
        self.assertEqual(action("B", "met", applicable=True, gain=True)[0], "COMPARE")
        self.assertEqual(action("C", "met", applicable=True)[0], "VERIFY_BASIS")
        self.assertEqual(action("A", "met")[0], "VERIFY_BASIS")
        self.assertEqual(action("D", "overlap", critical=True)[0], "HOLD_AFFECTED")


if __name__ == "__main__":
    unittest.main()
