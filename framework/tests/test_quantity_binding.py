"""Public false positives at the quantity/provenance boundary. No model or network."""
import csv
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import engineering_workflow as wf
import quantity_diagnostic as diag
import quantity_review as q
import research_preflight as gate

ERR = "读数绝对误差上界 0.01 kPa。"
ORIGIN = "每步目标 2 ± 0.1 mm。读数绝对误差上界 0.01 mm。"


def review(text,col="pressure_kPa",value="5",rev="R4",mapping=None):
    raw = f"series\trevision\tstep\t{col}\nE3\t{rev}\t1\t{value}\n".encode()
    author = []
    if mapping:
        spec = dict.fromkeys(q.MAPPING,"-")
        spec.update(source="raw.tsv",column=col,axis="step",groups="series,revision",
                    unit=q.initial_unit(col),kind=q.text_kind(col),refs="1")
        spec.update(mapping)
        author.append(spec)
    basis,pts,_ = q.tables("raw.tsv",raw,q.evidence(text),author,not author)
    return dict(zip(q.DEFINITIONS,basis[0])), [dict(zip(q.POINTS,p)) for p in pts]


class Binding(unittest.TestCase):
    def test_origin_binds_only_its_own_unit(self):
        for suffix in ("cm","kPa","mystery","mm/s","mm²","mm · s",""):
            doc = f"R4 原点定义为 1 {suffix}，"+ORIGIN
            for mapping in (None,dict(origin_i="0",origin="1",origin_error="0")):
                b,p=review(doc,"position_mm","3",mapping=mapping)
                self.assertFalse(any(r["operator"]!="raw" for r in p),(suffix,b))
        b,p=review("R4 原点定义为 1 mm，"+ORIGIN,"position_mm","3")
        self.assertEqual([r["finding"] for r in p if r["operator"]=="difference"],["INSIDE"])

    def test_bare_zero_may_not_jump_units(self):
        doc="x₀ 定义为 0，其他每个 x 读数的绝对误差上界为 0.005 mm。"
        cols=["position_mm","increment_deg"]
        self.assertNotIn("origin",q.infer(cols[1],cols,q.evidence(doc))[0])
        self.assertNotIn("origin",q.infer(cols[0],cols,q.evidence("x₀=0。"))[0])
        self.assertEqual(q.infer(cols[0],cols,q.evidence(doc))[0]["origin"],0)
        b,p=review("按 0 mm 为起始坐标。"+ORIGIN,"position_mm","2",
                   mapping=dict(origin_i="0",origin="0",origin_error="0",target="2",tolerance="0.1",error="0.01"))
        self.assertEqual(p[1]["finding"],"INSIDE")
        b,p=review("压力目标 3 ± 1 kPa。"+ERR,"pressure_foo","3",
                   mapping=dict(unit="kPa",target="3",tolerance="1",error="0.01"))
        self.assertFalse(p)

    def test_origin_spread_is_not_zero(self):
        for doc in ("x₀=1 ± 0.5 mm，","x_0 = 1 mm ± 0.5 mm，"):
            b,p=review(doc+ORIGIN,"position_mm","3")
            self.assertEqual(q.fmt(b["origin_error"]),"0.5")
            self.assertEqual(q.fmt(p[1]["error"]),"0.51")
            self.assertEqual(p[1]["finding"],"OVERLAP")
            b,p=review(doc+ORIGIN,"position_mm","3",mapping=dict(origin_i="0",origin="1",origin_error="0"))
            self.assertFalse(p)

    def test_conflict_on_either_limit_holds_both(self):
        for text in ("压力上限 2 kPa。压力上限 3 kPa。压力下限 1 kPa。",
                     "压力上限 8 kPa。压力下限 6 kPa。压力下限 7 kPa。",
                     "压力上限 0.003 MPa。压力下限 1 kPa。",
                     "压力下限 1 kPa。压力上限待定。"):
            b,p=review(text+ERR)
            self.assertIn("CONFLICT_LIMITS",b["notes"])
            self.assertIsNone(b["lower"])
            self.assertIsNone(b["upper"])
            self.assertEqual(p[0]["finding"],"NO_TARGET")
            _,p=review(text+ERR,mapping=dict(error="0.01"))
            self.assertFalse(p)

    def test_non_exceedance_is_not_an_incomplete_two_sided_interval(self):
        for verb in ("不得超过","不应大于","不得高于","不超过","≤","<="):
            _,p=review(f"压力下限 1 kPa。压力{verb} 3 kPa。"+ERR)
            self.assertEqual(p[0]["finding"],"OUTSIDE",verb)
        _,p=review("压力上限 9 kPa。压力不得低于 7 kPa。"+ERR)
        self.assertEqual(p[0]["finding"],"OUTSIDE")

    def test_explicit_revision_and_multiline_scope(self):
        for other in ("A 版", "A版", "版本 A", "rev A", "Revision A", "R4"):
            text=other+"压力上限 6 kPa。"+ERR
            b,p=review(text,rev="B")
            self.assertIn("OTHER_REVISION_EXCLUDED",b["notes"])
            self.assertEqual(p[0]["finding"],"NO_TARGET")
            _,p=review(text,rev="B",mapping=dict(error="0.01"))
            self.assertFalse(p)
        text="R4\n压力上限 6 kPa。"+ERR+"\nR5\n压力限值待定。"
        self.assertEqual(review(text,rev="R4")[1][0]["finding"],"INSIDE")
        self.assertEqual(review(text,rev="R5")[1][0]["finding"],"NO_TARGET")
        self.assertEqual(review("B 版压力上限 6 kPa。"+ERR,rev="B")[1][0]["finding"],"INSIDE")

    def test_statistical_uncertainty_is_not_a_deterministic_bound(self):
        for evidence in ("仪器误差标准差 0.01 kPa。","读数误差 RMS 0.01 kPa。",
                         "测量误差标准不确定度 0.01 kPa。","读数误差 ±0.01 kPa，置信度 95%。",
                         "仪器误差为 0.01 kPa。","仪器误差为 ±0.01 kPa (2σ)。"):
            text="压力上限 5.05 kPa。"+evidence
            b,p=review(text)
            self.assertIsNone(b["error"],evidence)
            self.assertEqual(p[0]["finding"],"UNKNOWN_ERROR")
            _,p=review(text,mapping=dict(error="0.01"))
            self.assertFalse(p)

    def test_no_compatibility_conversion_of_digits_or_units(self):
        for token in ("10²","1₂","⑨","²","1⁻²","Ⅲ"):
            b,p=review("压力上限 5.05 kPa。"+ERR,value=token)
            self.assertFalse(p)
        self.assertEqual(q.fmt(q.num("１２.４")),"12.4")
        self.assertEqual(q.initial_unit("单位面积（mm²）"),"mm2")
        b,p=review("张力上限 6 N·m。读数误差上界 0.01 N。","force_N")
        self.assertIsNone(b["upper"])
        self.assertEqual(p[0]["finding"],"NO_TARGET")

    def test_other_dimension_and_column_cannot_supply_a_limit(self):
        for col in ("diameter_mm","直径（mm）"):
            b,p=review("厚度上限 8 mm。读数绝对误差上界 0.01 mm。",col)
            self.assertIsNone(b["upper"])
            self.assertIn("OTHER_MEASURE_EXCLUDED",b["notes"])
            b,p=review("厚度上限 8 mm。直径上限 4 mm。读数绝对误差上界 0.01 mm。",col)
            self.assertEqual(p[0]["finding"],"OUTSIDE")
            b,p=review("厚度目标为 8 ± 1 mm。读数误差上界 0.01 mm。",col,
                       mapping=dict(target="8",tolerance="1",error="0.01"))
            self.assertFalse(p)

    def test_complete_numbers_and_compound_units_are_shared_by_diagnostics(self):
        for src,claim in (("4 mm/s","4 mm"),("4 mm / s","4 mm"),("4 mm²","4 mm"),
                          ("4 N·m","4 N"),("4 mm s⁻¹","4 mm"),("4 N/m","4 N"),("4 mm^2","4 mm"),
                          ("4 mm/s²","4 mm/s"),("4 kPa·s","4 kPa"),
                          ("1,234 mm","234 mm"),("11,234.56 cm","234.56 cm"),("1 234 cm","234 cm"),
                          ("4 cm","7 cm"),("4 kN","7 kN")):
            self.assertTrue(gate.warnings(src,claim,False),(src,claim))
            self.assertFalse(gate.warnings(src,src,False))
            draft="id\tkind\tneeds\tanchor\tclaim\nqty\tcheck\tx\t-\t"+claim
            out=diag.compare(src,draft,[],{})
            row=next(csv.DictReader(StringIO(out["issues.tsv"].decode()),delimiter="\t"))
            self.assertEqual(row["possible_source"],"UNRESOLVED")
        self.assertEqual(gate.MEASURE.findall("4 mm/s"),[("4","mm/s")])
        self.assertEqual(gate.MEASURE.findall("1,234 mm"),[("1,234","mm")])

    def test_mixed_edits_are_not_an_automatic_skip(self):
        for request in ("翻译表题，并判断读数是否合格。","翻译表题并校核数据。","整理测量记录并分析变差。"):
            self.assertEqual(wf.route(request,[Path("obs.tsv")])[0],"RESEARCH")
        for request in ("翻译表题。","翻译测量分析表，原样保留数据。","翻译表题，不要判断读数是否合格。"):
            self.assertEqual(wf.route(request,[Path("obs.tsv")])[0],"SKIP")
