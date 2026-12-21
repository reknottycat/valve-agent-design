"""Public regressions for research routing. None authenticate physical evidence."""
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import review_packet as gate
import research_sources as sources
from research_trace import CHALLENGE


def save(path, fields, rows):
    with path.open("w") as f:
        w=csv.writer(f,delimiter="\t",lineterminator="\n")
        w.writerow(fields.split())
        w.writerows(rows)


class Audit(unittest.TestCase):
    def setUp(self):
        box=TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.x=Path(box.name)
        self.c=self.x/"case"
        self.c.mkdir()
        (self.x/"verification").mkdir()
        self.pin=self.x/"verification"/"screen.tsv"
        self.pin.write_text("A-ring 31\nB-ring 32\nC-ring 33\n")
        self.lines=["A 方案环厚读数。31。","B 方案环厚读数。32。","C 方案环厚读数。33。"]
        (self.c/"later.md").write_text("\n".join(self.lines)+"\n")
        (self.x/"packet-scope.txt").write_text("OPEN\n")
        save(self.x/"operation-review.tsv","id part operation status next boundary",
             [["R-01","R","配磨","明确未覆盖","核查路径","NO_TRANSFER"]])
        save(self.x/"design-update.tsv","id findings",[["Fit","REUSE_FOR_REVIEW"]])
        save(self.c/"first.tsv",gate.FIRST,[
            ["Fit","check","-","配合判断","已有试验"],
            *[[v,"option","Fit","-",v+"座圈"] for v in "ABC"]])
        save(self.c/"challenge.tsv",CHALLENGE,[["main","Fit","对照结果","检查热胀"]])
        self.actions=[["Fit","verify","比较结果","材料对照"]]+[
            [v,"drop" if v=="C" else "verify",line.split("。")[0],"有条件对照"]
            for v,line in zip("ABC",self.lines)]
        self.opts=[[v,p,s,"更换方便","一套夹具","热胀超限",self.pin.name,gate.rc.digest(self.pin),
                    str(i),str(30+i),"适用于台架","先按审查意见复核","R-01"]
                   for i,(v,p,s) in enumerate(zip("ABC",["止口","弹性保持","螺纹锁紧"],
                                                ["PRIMARY","ALTERNATE","REJECT"]),1)]

    def row(self,pending=(),gaps=()):
        save(self.c/"update.tsv",gate.UPDATE,self.actions)
        if self.opts:
            save(self.c/"options.tsv",gate.OPTIONS,self.opts)
        return gate.decision_rows(self.x,pending,"SELF_REVIEW",source_gaps=gaps)[0]

    def test_choice_can_be_reviewed_but_operations_stay_open(self):
        r=self.row()
        self.assertEqual(r["route"],"REVIEW_CANDIDATE")
        self.assertIn("只审",r["next"])
        self.assertEqual(r["boundary"],"NO_TRANSFER")
        self.assertIn("明确未覆盖",(self.x/"operation-review.tsv").read_text())

    def test_no_handoff_for_missing_research_or_omitted_options(self):
        self.opts=[]
        self.assertIn("INCOMPLETE_OPTIONS",self.row()["reason"])

    def test_option_cannot_use_the_rejected_counterexample(self):
        self.opts[0][8:10]=["3","33"]
        self.assertIn("CHECK_ORIGINAL_A",self.row()["reason"])

    def test_actor_does_not_assign_research_to_engineer(self):
        self.opts[0][11]="工程师负责查厂家目录并补刀具型号"
        r=self.row()
        self.assertEqual(r["route"],"AI_CONTINUE")
        self.assertNotIn("工程师",r["next"])

    def test_counter_review_and_missing_receipt(self):
        self.assertIn("SIDE_REVIEW_FIRST",self.row([{"_state":"SIDE_REQUIRED"}])["reason"])
        self.assertIn("CHECK_RESEARCH_RECEIPT",self.row(gaps=["CHECK_RESEARCH_RECEIPT"])["reason"])
        self.actions[0][1]="open"
        self.assertIn("CHECK_DISPOSITION",self.row()["reason"])

    def test_originals_and_repeated_mechanism(self):
        self.pin.write_text("changed\n")
        self.opts[1][1]=self.opts[0][1]
        reason=self.row()["reason"]
        self.assertIn("CHECK_ORIGINAL_A",reason)
        self.assertIn("DUPLICATE_PRINCIPLE",reason)

    def test_unknown_operation_or_wrong_edition(self):
        self.opts[1][-1]="R-999"
        self.assertIn("CHECK_OPERATIONS_B",self.row()["reason"])
        save(self.x/"design-update.tsv","id findings",[["Fit","WRONG_EDITION"]])
        self.assertIn("CHECK_DESIGN",self.row()["reason"])

    def test_query_boundaries(self):
        for tag,q in [("ut","output shaft"),("rt","shaft support"),("ra","support bracket")]:
            self.assertFalse(sources._method_weight(tag,q))
        self.assertTrue(sources._method_weight("ra","测ra1.6"))
        self.assertTrue(sources._method_weight("rt","焊缝rt"))
        self.assertTrue(sources._method_weight("铸件无损检测","无损检测"))
        self.assertFalse(sources._method_weight("铸件无损检测","检测"))

    def test_method_snapshot_and_negative_control(self):
        fields="id structure keywords application exclude inputs method counterexample verification source revision locator url sha256 rights status"
        data=self.x/"a"
        save(data,fields,[["M","滚动轴承","轴承座|转轴",*(["线索"]*10),"3"*64,"索引","CANDIDATE"]])
        digest=gate.rc.digest(data)
        snapshot=self.x/("methods-"+digest+".tsv")
        data.rename(snapshot)
        (self.x/"methods.sha256").write_text(digest)
        _,hits=sources.method_cards(self.x,[("Gear","减速机轴承座配合")])
        self.assertEqual(hits[0][2],"Gear")
        self.assertEqual(sources.method_cards(self.x,[("Oil","冷却器检漏")])[1],[])
        snapshot.write_text("modified")
        with self.assertRaisesRegex(ValueError,"METHOD_DRIFT"):
            sources.method_cards(self.x,[("Gear","轴承座")])
