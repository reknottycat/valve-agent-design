"""Public method regressions, not independent discovery or release."""
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from datetime import date

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import engineering_workflow as wf
import design_questions as dq
import review_cycle as rc

class Transfer(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.case = self.root/"case"
        self.case.mkdir()
        self.raw = "设计减速机轴承座。校核支承载荷和温升。"
        (self.case/"main.md").write_text(self.raw)
        folder = self.root/"verification"
        folder.mkdir()
        p = folder/"reading.tsv"
        p.write_text("座孔径\t48\n无焊缝\n")
        self.row = "座孔 座孔径 mm 底面 R3 热态 铸钢".split()
        self.result = self.row + ["48","-","-","-",p.name,rc.digest(p),"1","REUSE","核对原件"]
        self.questions = {
            n: [topic,"设计减速机轴承座","座孔在负荷下是否满足配合要求？",*self.row,"FIXED","DERIVED","-","-","-","48","同版复算","图样","结构"]
            for n,topic in [("Seat","interface"),("Load","function,duty"),("Fit","interface"),("Heat","environment")]
        }
        self.graph = dict(Baseline=("base","-"),Load=("risk","Baseline"),Seat=("check","Baseline"),
                          Fit=("link","Seat"),Heat=("check","Baseline"),A=("option","Fit,Load"),
                          B=("option","Seat,Load"),Pick=("pick","A,B"))
        self.outputs = {n:list(self.result) for n in self.questions}

    def report(self,stage="impact"):
        def write(name,fields,rows):
            (self.case/(name+".tsv")).write_text("\t".join(fields.split())+"\n"+"".join(
                "\t".join([n,*r])+"\n" for n,r in rows.items()))
        write("design",dq.QUESTIONS,self.questions)
        write("design-results",dq.RESULTS,self.outputs)
        write("first",dq.FIRST,{n:[k,p,"设计减速机轴承座","分析"] for n,(k,p) in self.graph.items()})
        write("tasks",dq.TASKS,{n:["P0","热态","复核","可用","卡滞","复审"]
                               for n,(k,p) in self.graph.items() if k in {"check","risk","link"}})
        return {r[0]:r[11] for r in (line.split("\t") for line in dq.report(
            self.root,stage,date.today()).splitlines()[1:])}

    def test_ordinary_request_and_editorial_control(self):
        self.assertEqual(wf.route(self.raw)[0],"RESEARCH")
        self.assertEqual(wf.route("把原材料表译成俄文，原样保留所有数值")[0],"SKIP")
        self.assertIn("environment",dict(dq.prompts(self.raw)))

    def test_complete_branch_deleted_even_when_output_deleted(self):
        del self.graph["Heat"],self.outputs["Heat"]
        self.assertIn("MISSING_BRANCH",self.report("first")["Heat"])
        del self.questions["Heat"]
        self.assertIn("?environment",self.report("first"))

    def test_same_value_wrong_quantity_and_locality(self):
        self.outputs["Seat"][1]="座外径"
        r=self.report()
        self.assertIn("WRONG_QUANTITY",r["Seat"])
        self.assertIn("CHECK_UPSTREAM=Seat",r["Fit"])
        self.assertEqual(r["Load"],"REUSE_FOR_REVIEW")

    def test_mixed_material_revision_state(self):
        self.outputs["Seat"][4:7]=["R1","冷态","铝合金"]
        self.assertEqual(self.report()["Seat"], "WRONG_REVISION;WRONG_STATE;WRONG_MATERIAL")

    def test_no_standard_reuse_and_explicit_exclusion(self):
        self.assertEqual(set(self.report().values()),{"REUSE_FOR_REVIEW"})
        self.questions["Heat"][10:12]=["VARIABLE","EXCLUDED"]
        self.questions["Heat"][15]="-"
        self.outputs["Heat"][7]="无焊缝"
        self.outputs["Heat"][-3:-1]=["2","EXCLUDED"]
        self.assertEqual(self.report()["Heat"],"EXCLUDED_FOR_REVIEW")
        (self.root/"verification/reading.tsv").write_text("不同输出")
        self.assertIn("CHECK_ORIGINAL",self.report()["Heat"])

    def test_orphan_and_missing_output(self):
        self.outputs["Extra"]=self.outputs.pop("Heat")
        self.assertIn("UNPLANNED_OUTPUT",self.report()["Extra"])
        self.assertIn("MISSING_OUTPUT",self.report()["Heat"])
        self.assertNotIn("Extra",self.report("first"))

    def test_standard_edition_and_applicability(self):
        self.questions["Seat"][11:15]=["STANDARD","Spec","R4","表A"]
        self.outputs["Seat"][8:11]=["Spec","R4","表A"]
        row=["Spec","DEMO","R2","https://example.org","表B",date.today().isoformat(),"-","-",
             "SUPERSEDED","EXCERPT","CANDIDATE","OPEN","-","Seat","待复核"]
        (self.case/"standards.tsv").write_text("\t".join(rc.NORMS.split())+"\n"+"\t".join(row)+"\n")
        for issue in ("NOT_CURRENT","CHECK_CITATION","CHECK_SCOPE","READ_ORIGINAL"):
            self.assertIn(issue,self.report()["Seat"])
