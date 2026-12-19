"""Public centered measurements, compound units and genuine cumulative rules."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import quantity_review as q
from research_preflight import warnings


def review(col,text,author=False):
    values = ("series\trevision\tstep\t"+col+"\n"+
              "".join(f"M2\tR7\t{i}\t{value}\n" for i,value in enumerate(("13","13.5","14"),1)))
    mapping = []
    if author:
        entry = dict.fromkeys(q.MAPPING,"-")
        entry.update(source="input.tsv",column=col,axis="step",groups="series,revision",kind="direct",
                     unit="N·m",target="13",tolerance="0.4",error="0.1",refs="1")
        mapping.append(entry)
    b,p,_=q.tables("input.tsv",values.encode(),q.evidence(text),mapping,not author)
    return dict(zip(q.DEFINITIONS,b[0])), [r[-1] for r in p]


class Center(unittest.TestCase):
    def test_unit_separator_is_not_a_sample_index(self):
        for center in ("13 ± 0.4 N·m", "13 N·m ± 0.4 N·m", "13 N·m，双侧容差 ±0.4 N·m",
                       "13 N·m，对称公差为 ±0.4 N·m", "13 +/- 0.4 N·m"):
            for author in (False,True):
                b,states=review("torque_N·m",f"R7 转矩目标 {center}。读数绝对误差上界 0.1 N·m。",author)
                self.assertEqual(q.fmt(b["target"]),"13",center)
                self.assertEqual(q.fmt(b["tolerance"]),"0.4")
                self.assertIsNone(b["total_target"])
                self.assertEqual(states,["INSIDE","OVERLAP","OUTSIDE"])

    def test_exact_unit_spellings_and_different_dimensions(self):
        for u in ("N·m","N⋅m","N*m","Nm","N m"):
            b,s=review("扭矩（"+u+"）",f"R7 力矩目标 13 ± 0.4 {u}。示值误差上界 0.1 {u}。")
            self.assertEqual(s,["INSIDE","OVERLAP","OUTSIDE"],(u,b))
            _,s=review("force_N",f"拉力目标 13 ± 0.4 {u}。读数绝对误差上界 0.1 N。")
            self.assertNotIn("INSIDE",s)
            self.assertTrue(warnings(f"13 {u}","13 N",False))
        self.assertNotEqual(q.unit("Nm"),q.unit("nm"))

    def test_conflicting_source_and_uncertain_bounds(self):
        wrong = ("张力目标 13 ± 0.4 N·m。读数绝对误差上界 0.1 N·m。",
                 "扭矩目标 13 N，双侧容差 ±0.4 N·m。读数绝对误差上界 0.1 N·m。",
                 "R2 扭矩目标 13 ± 0.4 N·m。读数绝对误差上界 0.1 N·m。",
                 "扭矩目标 13 ± 0.4 N·m。仪器误差标准差 0.1 N·m。",
                 "扭矩目标 13 ± 0.4 N·m。扭矩目标 13 ± 0.8 N·m。读数误差上界 0.1 N·m。")
        for text in wrong:
            for author in (False,True):
                b,s=review("torque_N·m",text,author)
                self.assertFalse(set(s)&{"INSIDE","OUTSIDE"},(text,b,s))
        for column,u in (("force_N·m","N·m"),("torque_N","N")):
            b,s=review(column,f"目标为 13 ± 0.4 {u}。读数误差上界 0.1 {u}。")
            self.assertIn("NAME_UNIT_CONFLICT",b["notes"])
            self.assertNotIn("INSIDE",s)

    def test_explicit_sample_factors_still_require_a_cumulative_channel(self):
        for rule in ("i × 13", "13 × i", "k · 13", "13 * n", "N × 13"):
            b,s=review("torque_N·m",f"扭矩目标 {rule} ± 0.4 N·m。读数绝对误差上界 0.1 N·m。")
            self.assertEqual(q.fmt(b["total_target"]),"13")
            self.assertIsNone(b["target"])
            self.assertEqual(s,["NO_TARGET"]*3)
