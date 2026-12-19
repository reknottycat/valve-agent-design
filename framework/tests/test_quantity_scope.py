"""Local public controls for exact quotes. These do not certify the submitted design."""
import csv
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import quantity_diagnostic as diag
import research_preflight as gate


class ScopedLiterals(unittest.TestCase):
    def rejected(self, source, claim):
        self.assertTrue(gate.warnings(source, claim, False), (source, claim))

    def accepted(self, source, claim):
        self.assertFalse(gate.warnings(source, claim, False), (source, claim))

    def test_revision_heading_scope_does_not_follow_identical_numbers(self):
        s = "R6\n压力 11 kPa。\nR7\n压力 8 kPa。"
        self.rejected(s, "R7 压力 11 kPa。")
        self.rejected(s, "R6 压力 11 kPa，R7 压力 11 kPa。")
        self.accepted(s, "R6 压力 11 kPa，R7 压力 8 kPa。")
        self.rejected(s, "R6 与 R7 压力 11 kPa。")
        self.rejected("R6 压力 11 kPa，R7 压力 8 kPa。", "R7\n压力 11 kPa。")

    def test_version_tags_are_not_truncated(self):
        for a,b in (("A版","B版"),("修订版 A","修订版 B"),("修订 A","修订 B"),
                    ("版本号 A","版本号 B"),("Rev. A","Rev. B"),("Ｒ３","Ｒ４"),
                    ("R-03","R-04"),("A 修订版","B 修订版"),("R3","R3A"),("v1.2","v1.2.1")):
            with self.subTest(a=a,b=b):
                self.rejected(a+" 厚度 14 mm。", b+" 厚度 14 mm。")
                self.accepted(a+" 厚度 14 mm。", a+" 厚度 14 mm。")
        self.rejected("旧版 厚度 14 mm。", "新版 厚度 14 mm。")

    def test_attachment_metadata_cannot_supply_or_relabel_evidence(self):
        heading = "附件 1　R5 宽度 11 mm.md　SHA256 " + "b"*64
        source = f"R5\n{heading}\n\n宽度 7 mm。"
        self.rejected(source, "R5 宽度 7 mm。")
        self.rejected(source, "R5 宽度 11 mm。")
        self.accepted(source, "宽度 7 mm。")
        self.rejected("", heading)

    def test_known_names_in_same_units_are_not_interchangeable(self):
        for a,b,u in (("直径","厚度","mm"),("半径","孔径","mm"),("内径","外径","mm"),
                      ("入口压力","出口压力","kPa"),("压力","应力","MPa"),
                      ("弯矩","扭矩","N·m"),("宽度","深度","mm")):
            with self.subTest(a=a,b=b):
                self.rejected(f"R5 {a} 7 {u}。", f"R5 {b} 7 {u}。")
        self.rejected("R5 读数 7 mm。", "R5 厚度 7 mm。")
        self.rejected("读数 7 mm。", "R5 读数 7 mm。")
        self.rejected("R5 宽度 7 mm。R7 厚度 7 mm。", "读数 7 mm。")
        self.accepted("R5 进口压力 7 kPa，出口压力 4 kPa。", "R5 入口压力 7 kPa。")

    def test_tsv_revision_and_column_must_coincide(self):
        s = "\ufeffseries\t修订版\tthickness\twidth\nS\tA\t24 mm\t10 mm\nQ\tB\t22 mm\t24 mm"
        self.rejected(s, "B 版厚度 24 mm。")
        self.accepted(s, "B 版宽度 24 mm。")
        self.rejected(s.replace("width","ＴＨＩＣＫＮＥＳＳ"), "B 版厚度 24 mm。")
        self.rejected(s.replace("series","revision"), "B 版宽度 24 mm。")
        self.rejected(s.replace("\tB\t", "\t\t"), "B 版宽度 24 mm。")

    def test_same_gate_in_diagnostics_with_sourced_anchor_and_unicode_offsets(self):
        src="A 版厚度为 24 mm。B 版厚度为 22 mm。B 版宽度为 24 mm。"
        draft="id\tkind\tneeds\tanchor\tclaim\nOne\tbase\t-\tB 版厚度为 22 mm\t核实厚度 24 mm。\n"
        self.assertIn(("One","UNSOURCED_QUANTITY"),gate.warnings(src,draft,True))
        out=diag.compare(src,draft,[],{})
        issues=list(csv.DictReader(StringIO(out["issues.tsv"].decode()),delimiter="\t"))
        matches=list(csv.DictReader(StringIO(out["matches.tsv"].decode()),delimiter="\t"))
        self.assertEqual([(r["claim_revision"],r["claim_quantity"],r["possible_source"]) for r in issues],
                         [("b","thickness","UNRESOLVED")])
        self.assertEqual({r["relation"] for r in matches},{"OTHER_REVISION","OTHER_QUANTITY"})
        i=issues[0]
        self.assertEqual(draft.splitlines()[1][int(i["column_start"])-1:int(i["column_end"])],"24 mm")

    def test_raw_and_derived_candidates_require_explicit_revision(self):
        claim="R7 厚度 14 mm。"
        draft="id\tkind\tneeds\tanchor\tclaim\nOne\tbase\t-\t-\t"+claim+"\n"
        raw="step\trevision\tthickness_mm\n1\tR6\t14\n".encode()
        summary=("operator\tn\tsource\tseries\tcolumn\tunit\tsegment\tstart\tend\tmean\n"
                 "direct\t2\traw.tsv\trevision=R6\tthickness_mm\tmm\tall\t1\t2\t14\n")
        out=diag.compare("R6 厚度 14.000 mm。",draft,[(Path("raw.tsv"),raw)],
                         {"quantity-auto-summary.tsv":summary})
        matches=list(csv.DictReader(StringIO(out["matches.tsv"].decode()),delimiter="\t"))
        self.assertEqual([r["kind"] for r in matches],["TEXT_FORMAT","TABLE_CELL","DERIVED"])
        self.assertEqual({r["relation"] for r in matches},{"OTHER_REVISION"})
        self.assertEqual({r["boundary"] for r in matches},{"NO_TRANSFER"})
