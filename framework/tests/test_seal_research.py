"""Regressions for the archival C1/C2 ambiguity and the omitted open ring."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import seal_research as seal


class SealReview(unittest.TestCase):
    def test_equal_cavity_height_must_not_hide_changes(self):
        # Synthetic integers, no archival dimensions. Same sum, different profiles.
        first = dict(groove_depth_mm=5, seat_relief_mm=1, lip_R_mm=1)
        second = dict(groove_depth_mm=4, seat_relief_mm=2, lip_R_mm=2)
        roots = seal.changes(first, second)
        self.assertEqual(roots, {"槽形", "座面"})
        self.assertEqual({p[-1] for p in seal.paths(roots)}, set(seal.EVIDENCE))
        self.assertEqual(len(list(seal.tasks(roots))), 7)
        self.assertEqual(seal.paths(seal.changes(first, first)), [])

    def test_missing_tolerance_is_not_a_confirmed_zero(self):
        old = {"seat_relief_tolerance_mm": None}
        self.assertIn("座面", seal.changes(old, {"seat_relief_tolerance_mm": 0}))
        self.assertIn("座面", seal.changes(old, old))
        with self.assertRaisesRegex(ValueError, "UNMAPPED_PARAMETER"):
            seal.changes(old, {"new_feature": 1})

    def test_vent_alone_does_not_require_a_stem_redesign(self):
        triggered = seal.changes({"vent_inner_mm": 10}, {"vent_inner_mm": 11})
        affected = {p[-1] for p in seal.paths(triggered)}
        self.assertIn("流通面积与压降", affected)
        self.assertNotIn("阀杆与压鞋载荷", affected)

    def test_real_record_only_and_wrong_pack(self):
        report = seal.report()
        for evidence in ("阀座内漏", "阀杆填料外漏", "体盖接合处外漏", "HOLD", "未执行历史方案比较"):
            self.assertIn(evidence, report)
        with tempfile.TemporaryDirectory() as tmp:
            wrong = Path(tmp) / "wrong.zip"
            wrong.write_bytes(b"untrusted")
            with self.assertRaisesRegex(ValueError, "PDR1_IDENTITY_MISMATCH"):
                seal.report(pdr1=wrong)
