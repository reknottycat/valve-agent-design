"""Holdout-independent checks for wrong table reuse and unproved retention."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import research_options as research


class ResearchOptions(unittest.TestCase):
    def test_pressure_direction_only_applies_to_rectangular_gland(self):
        default = research.report()
        self.assertIn("压差方向待核", default)
        self.assertNotIn("d₇", default)
        for side, symbol, other, table in (("internal", "d₇", "d₈", "12"), ("external", "d₈", "d₇", "13")):
            result = research.report(pressure_side=side)
            self.assertEqual(result.count(symbol), 1)
            self.assertIn("表 2、3、" + table, result)
            self.assertNotIn(symbol, result.split("### 燕尾槽")[1])
            self.assertNotIn(other, result)

    def test_mechanical_capture_is_a_scenario_not_measured_retention(self):
        result = research.report(pressure_side="internal", require_capture=True, no_added_parts=True)
        self.assertEqual(result.count("本情景排除"), 2)
        self.assertIn("燕尾槽与弹性 O 形圈 · 待核", result)
        self.assertNotIn("d₇", result)
        self.assertIn("HOLD", result)
        self.assertEqual(research.report().count(" · 待核\n"), 3)

    def test_distinct_load_paths(self):
        def affected(cause):
            return {p[-1] for p in research.seal.paths([cause])}
        self.assertIn("阀盘与阀座强度", affected("压缩限位"))
        self.assertIn("流通面积与压降", affected("独立压环"))
        self.assertNotIn("流通面积与压降", affected("接触带宽度"))

    def test_retention_loss_can_restrict_flow_without_an_assumed_leak(self):
        # Historical miss. Inspect the path, not a keyword already in the baseline.
        chain = ("过盈座圈", "温差与剩余过盈", "固持不足", "座圈移位",
                 "侵入流道", "流道连通", "流通面积与压降")
        self.assertIn(chain, research.seal.paths(["过盈座圈"]))
        self.assertNotIn(" → ".join(chain), research.report())
        self.assertIn(" → ".join(chain), research.report(interference_seat=True))
        self.assertIn("保持件移位 → 侵入流道", research.report())
        self.assertNotIn("保持件移位 → 侵入流道", research.report(no_added_parts=True))
