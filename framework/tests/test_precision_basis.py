"""Precision provenance on the WF path. These are disclosed regression cases."""
import sys
from datetime import date
from pathlib import Path
import unittest
import tempfile
import contextlib
import io
import runpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import engineering_review as er
import engineering_workflow as wf
import design_questions as dq
import review_cycle as rc


class Precision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = "复核减速机轴承座孔和端盖配合公差及粗糙度。"
        def make(schema, raw):
            return dict(zip(schema.split(), raw.split(), strict=True))
        self.q=make(dq.QUESTIONS, "Fit precision 复核 哪种公差 座孔 直径 mm 轴 R2 冷态 铸钢 VARIABLE STANDARD P 2020 T2 48 量测 图纸 结构")
        self.r=make(dq.TOLERANCE, "Fit R2 原图A RECOMMENDED P PRODUCT 采推荐 复算A 量测B")
        self.n=make(rc.NORMS,f"P S 2020 https://example.org T2 {date.today()} - - CURRENT READ CANDIDATE IN_SCOPE 对照 Fit 待复审")

    def gaps(self,handoff=True):
        return dq.tolerance_checks(self.raw,{"Fit":self.q},{"Fit":self.r},{"P":self.n},date.today(),handoff=handoff)["Fit"]

    def test_normal_entry_and_missing_question(self):
        p=self.root/"task.md"
        p.write_text(self.raw)
        folder=self.root/"run"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wf.intake(folder,p,[],"auto",None,""),0)
            self.assertIn("tolerance.tsv",(folder/"instructions.md").read_text())
            self.assertEqual(er.inspect(folder/"case","cite"),2)
        self.assertEqual(wf.route("把原材料表译成俄文，原样保留所有数值")[0],"SKIP")

    def test_original_scope_and_version(self):
        self.assertEqual(self.gaps(),[])
        for k,value,flag in (("text","OFFICIAL_LIST","READ_ORIGINAL"),("use","CONTEXT","UNCONFIRMED_APPLICATION"),
                             ("edition","2022","CHECK_CITATION"),("affected","Z","CHECK_PRECISION_SOURCE"),
                             ("currency","FUTURE","NOT_CURRENT")):
            saved=self.n[k]
            self.n[k]=value
            self.assertIn(flag,self.gaps())
            self.n[k]=saved
        self.n.update(use="CONTRACT",currency="SUPERSEDED")
        self.assertIn("CHECK_LOCKED_EDITION",self.gaps())
        self.r["revision"]="R1"
        self.assertIn("CHECK_PRECISION_REVISION",self.gaps())

    def test_recommendation_vs_required_and_missing_test(self):
        self.q.update(basis="DERIVED",norm="-",edition="-",clause="-")
        self.r.update(choice="DERIVED",stack="-",inspection="-")
        self.assertEqual(self.gaps(False),[])
        self.assertEqual(self.gaps(),["CHECK_LIMIT_STACK","CHECK_MEASUREMENT"])
        self.r["product"]="REQUIRED"
        self.assertIn("RESOLVE_PRODUCT_CONFLICT",self.gaps())
        self.r["product"]="DEFAULT"
        self.assertIn("CHECK_SPECIAL_REQUIREMENT",self.gaps())
        self.r.update(product="NO_MATCH",ref="-",rationale="检索范围与极限反推见记录")
        self.assertEqual(self.gaps(False),[])

    def test_prior_seal_and_tamper(self):
        seal=runpy.run_path(str(wf.ROOT/wf.SEAL))["seal"]
        p=self.root
        for f in ("main.md","first.tsv","tasks.tsv","later.md","challenge.tsv","update.tsv"):
            (p/f).write_text("input")
        pin=seal(p,"first",None)
        (p/dq.TOL_FILE).write_text("observed")
        mid=seal(p,"impact",pin)
        self.assertIn(dq.TOL_FILE,(p/"impact.sha256").read_text())
        (p/dq.TOL_FILE).write_text("changed")
        with self.assertRaisesRegex(ValueError,"PRIOR_CONTENT_CHANGED"):
            seal(p,"update",mid)

    def test_general_table_cannot_override_required_or_default(self):
        self.q.update(norm="Generic")
        self.r.update(choice="GENERAL", product="REQUIRED")
        self.assertIn("RESOLVE_PRODUCT_CONFLICT",self.gaps())
        self.r.update(product="DEFAULT")
        self.assertIn("CHECK_SPECIAL_REQUIREMENT",self.gaps())
        self.r.update(choice="INPUT")
        self.q.update(basis="INPUT",norm="-",edition="-",clause="-",control="OPEN")
        self.assertIn("CHECK_SPECIAL_REQUIREMENT",self.gaps())
        self.q["control"]="FIXED"
        self.assertFalse(self.gaps())

    def test_no_catalog_exclusion_or_silent_omission(self):
        self.r.update(product="EXCLUDED",choice="DERIVED")
        self.q.update(basis="DERIVED",norm="-",edition="-",clause="-")
        self.n.update(application="EXCLUDED",text="EXCERPT",use="CONTEXT")
        self.assertIn("CHECK_PRECISION_SOURCE",self.gaps())
        self.n["text"]="READ"
        self.assertFalse(self.gaps())
        found=dq.tolerance_checks(self.raw,{"Fit":self.q},{},{"P":self.n},date.today(),handoff=True)
        self.assertEqual(found["Fit"],["MISSING_PRECISION_BASIS"])

    def test_negative_list_and_explicit_process(self):
        import drawing_gate as gate
        text = "复核公差。禁止重划、变更产品、生产试制、付费。"
        self.assertFalse(gate.downstream(text))
        self.assertFalse(gate.manufacturing(text))
        for addition in ("另请制定加工工序。", "请制作加工包", "生成CAM"):
            self.assertTrue(gate.downstream(text + addition))
            self.assertTrue(gate.downstream("禁止外发、试制、" + addition))
        self.assertTrue(gate.downstream(text, [Path("example.nc")]))

    def test_matching_placeholders_are_not_evidence(self):
        self.n.update(edition="待核",locator="?",binding="未知")
        self.q.update(edition="待核",clause="?")
        self.assertIn("CHECK_PRECISION_SOURCE",self.gaps())
        self.assertIn("CONFIRM_CONTRACT",self.gaps())

    def test_renaming_same_clause_is_not_a_second_basis(self):
        self.r.update(choice="GENERAL")
        self.q["norm"]="Generic"
        sources={"P":self.n,"Generic":dict(self.n,id="Generic",code="s")}
        gaps=dq.tolerance_checks(self.raw,{"Fit":self.q},{"Fit":self.r},sources,date.today(),handoff=True)
        self.assertIn("CHECK_GENERAL_SOURCE",gaps["Fit"])

    def test_negative_unsigned_and_exponent_are_distinct(self):
        folder=self.root/"verification"
        folder.mkdir()
        p=folder/"values.tsv"
        for line, good, bad in [("下偏差 − 0.02 mm","-0.02","0.02"),
                                ("下偏差 -0.02 mm","-0.02","0.02"),
                                ("测量误差 1e-3 mm","1e-3","1"),
                                ("有效直径 58.1 mm","58.1","8.1")]:
            p.write_text(line)
            data=dict(source=p.name,line="1",sha256=rc.digest(p))
            self.assertTrue(dq.evidence(self.root,dict(data,value=good)))
            self.assertFalse(dq.evidence(self.root,dict(data,value=bad)))

    def test_environment_and_size_are_separate(self):
        self.assertNotIn("precision",dict(dq.prompts("海水温度20±2℃，查材料耐蚀性")))
        self.assertIn("precision",dict(dq.prompts("校核孔径20±0.02")))
        self.assertIn("precision",dict(dq.prompts("长度 25±0.3 mm")))
