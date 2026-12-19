"""Detect the first-trial citation, baseline cardinality and quantity errors."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from research_preflight import warnings
from research_trace import FIRST


class ResearchPreflight(unittest.TestCase):
    def test_multiple_facts_cannot_silently_become_several_baselines(self):
        text = "\n".join([FIRST, "A\tbase\t-\tplate length\tOriginal",
                          "B\tbase\t-\tplate width\tDifferent measurement",
                          "C\tlink\tB\t短字 1\tIs it supported?",
                          "D\tcheck\tB\tstuds in line\tRecord mounting"])
        issues = warnings("plate length, plate width, 短字 1, M8 studs are in line", text, True)
        self.assertEqual(issues, [("paper", "ONE_BASELINE_REQUIRED"), ("C", "SHORT_ANCHOR"),
                                  ("D", "NONVERBATIM_ANCHOR"), ("paper", "STRUCTURE_NOT_READY")])

    def test_new_value_in_qualitative_answer_requires_review_even_if_arithmetic_is_right(self):
        self.assertEqual(warnings("直径 12 mm，另一件直径 8 mm", "半径差为2 mm。", False),
                         [("line_1", "UNSOURCED_QUANTITY")])
        self.assertFalse(warnings("尺寸 4.95 mm", "记录 4.95mm", False))

    def test_refuse_implicit_rescaling_and_sign_change(self):
        for one, two in (("10 US gpm", "10 Imperial gal/min"), ("−2 °C", "2 °C"),
                         ("0.1 mm", "100 µm"), ("0.02", "2%")):
            with self.subTest(a=one, b=two):
                self.assertTrue(warnings(one, two, False))


if __name__ == "__main__":
    unittest.main()
