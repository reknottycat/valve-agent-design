"""Public regression only. No network, actual advice, product or scored cases."""
from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework/tools"))
import engineering_workflow as wf
import quantity_review as q
import research_providers

DEMO = ROOT / "research/wf-001/entry"
DOC = ("R5 位置以起点为基准，x₀ 定义为 0 mm。每步目标为 2.00 ± 0.03 mm，"
       "累计目标为 i × 2.00 ± 0.08 mm。读数绝对误差上界为 0.005 mm。")
TSV = "series\trevision\tstep\tposition_mm\n"
SERIES = TSV + "".join(f"Q2\tR5\t{i}\t{x}\n" for i,x in enumerate([2,3.9,5.9,7.9,9.9,11.9],1))


def project(data=SERIES, doc=DOC, authored=()):
    raw = q.tables("input.tsv", data.encode("utf8"), q.evidence(doc), authored, not authored)
    return [[dict(zip(header, row)) for row in report]
            for header,report in zip((q.DEFINITIONS,q.POINTS,q.SUMMARY), raw)]


def mapping(**updates):
    row = dict.fromkeys(q.MAPPING,"-")
    row.update(source="input.tsv", column="position_mm", axis="step", groups="series,revision",
               kind="position", unit="mm", origin_i="0", origin="0", origin_error="0", error="0.005",
               target="2", tolerance="0.03", total_target="2", total_tolerance="0.08", refs="1")
    row.update(updates)
    return row


def rows(path):
    return list(csv.DictReader(path.read_text().splitlines(), delimiter="\t"))


class Quantity(unittest.TestCase):
    def test_position_and_bounds_not_a_test_of_raw_range(self):
        basis, points, summary = project()
        self.assertEqual(basis[0]["basis"],DOC)
        d = [r for r in points if r["operator"]=="difference"]
        self.assertEqual([(r["sample"],r["finding"]) for r in d if r["finding"]=="OUTSIDE"],[(2,"OUTSIDE")])
        self.assertEqual(q.fmt(d[0]["error"]),"0.005")
        self.assertEqual(q.fmt(d[1]["error"]),"0.01")
        self.assertEqual(q.fmt(d[1]["min_abs"]),"0.09")
        self.assertEqual(q.fmt(d[1]["max_abs"]),"0.11")
        total = [r for r in points if r["operator"]=="from_origin"]
        self.assertEqual(q.fmt(total[-1]["error"]),"0.005")
        self.assertEqual(q.fmt(total[-1]["deviation"]),"-0.1")
        last = {r["operator"]:r for r in summary if r["segment"]=="1/last_fifth"}
        self.assertEqual(last["difference"]["outside"],0)
        self.assertEqual(last["from_origin"]["outside"],1)
        self.assertEqual(last["difference"]["contrast"],"LOCAL_INSIDE_ENDPOINT_OUTSIDE")

    def test_interval_is_summed_and_direct_values_are_not(self):
        data = SERIES.replace("position_mm","increment_mm")
        _,p,_ = project(data)
        self.assertEqual({r["operator"] for r in p},{"interval","accumulated"})
        self.assertEqual(q.fmt(p[-1]["error"]),"0.03")
        self.assertEqual(q.fmt(p[-1]["value"]),"41.5")
        doc = "目标压力为 2.00 ± 0.03 MPa。读数绝对误差上界为 0.005 MPa。"
        _,p,_ = project(data.replace("increment_mm","pressure_MPa"),doc)
        self.assertEqual({r["operator"] for r in p},{"direct"})
        self.assertEqual([r["finding"] for r in p][:2],["INSIDE","OUTSIDE"])

    def test_direct_limit_and_uncertain_measurement(self):
        data = SERIES.replace("position_mm","pressure_kPa")
        doc = "压力上限 4 kPa。仪器误差上界为 0.2 kPa。"
        _,p,_ = project(data,doc)
        self.assertEqual([r["finding"] for r in p][:3],["INSIDE","OVERLAP","OUTSIDE"])
        b,p,_ = project(data,doc+"压力下限 5 kPa。")
        self.assertIn("CONFLICT_LIMITS",b[0]["notes"])
        self.assertEqual({r["finding"] for r in p},{"NO_TARGET"})

    def test_conflicting_measured_origin_and_distinct_series(self):
        data = SERIES.replace(TSV,TSV+"Q2\tR5\t0\t9\n")
        b,p,_ = project(data,DOC+"\n试验号 T6 读数误差上界为 0.1 mm。")
        self.assertIn("ORIGIN_CONFLICT",b[0]["notes"])
        self.assertEqual(q.fmt(b[0]["error"]),"0.005")
        self.assertNotIn("from_origin",{r["operator"] for r in p})

    def test_missing_origin_unknown_semantics_and_identity(self):
        doc = "每步目标为 2.00 ± 0.03 mm。读数绝对误差上界为 0.005 mm。"
        basis,p,_ = project(doc=doc)
        self.assertIn("NO_ORIGIN",basis[0]["notes"])
        self.assertEqual(len([r for r in p if r["operator"]=="difference"]),5)
        self.assertNotIn("from_origin",{r["operator"] for r in p})
        _,p,_ = project(SERIES.replace("position_mm","measurement_mm"),doc)
        self.assertEqual({r["operator"] for r in p},{"raw"})
        _,p,_ = project(SERIES.replace("Q2\tR5\t2","Q2\t?\t2"))
        self.assertFalse(any(r["operator"]=="difference" and r["sample"] in (2,3) for r in p))

    def test_conflicts_and_wrong_revision_do_not_guess(self):
        other = "R6 每步目标为 4 ± 0.1 mm。读数绝对误差上界为 0.001 mm。"
        basis,p,_ = project(doc=other)
        self.assertIn("REVISION_BASIS_MISSING",basis[0]["notes"])
        self.assertTrue(all(r["finding"]=="NO_TARGET" for r in p))
        basis,p,_ = project(doc=DOC+"\n"+other.replace("R6","R5"))
        self.assertIn("CONFLICT_TARGET",basis[0]["notes"])
        self.assertIn("CONFLICT_ERROR",basis[0]["notes"])
        self.assertFalse(any(r["finding"]=="OUTSIDE" for r in p))
        basis,p,_ = project(doc=DOC+"\nx₀ 定义为 3 mm。")
        self.assertIn("CONFLICT_ORIGIN",basis[0]["notes"])
        self.assertNotIn("from_origin",{r["operator"] for r in p})

    def test_mixed_groups_and_broken_axis(self):
        data = SERIES + SERIES.split("\n",1)[1].replace("Q2","Q9").replace("R5","R6")
        basis,points,_ = project(data,DOC+"\n"+DOC.replace("R5","R6").replace("0.005","0.007"))
        self.assertEqual(len(basis),2)
        self.assertEqual({q.fmt(b["error"]) for b in basis},{"0.005","0.007"})
        self.assertEqual(sum(r["operator"]=="difference" for r in points),12)
        for bad in ("NaN","Inf","-Infinity","1e99999",""):
            b,p,_ = project(SERIES.replace("3.9",bad))
            self.assertIn("ROW_3",b[0]["notes"])
            self.assertFalse(any(r["operator"]=="difference" and r["sample"] in (2,3) for r in p))
            self.assertTrue(any(r["operator"]=="difference" and r["sample"]==4 for r in p))
        for data in (SERIES.replace("Q2\tR5\t2\t3.9\n",""), SERIES.replace("R5\t2\t","R5\t1\t")):
            _,p,_ = project(data)
            self.assertFalse(any(r["operator"]=="difference" and r["sample"] in (2,3) for r in p))

    def test_unicode_duplicates_and_unit_conflicts(self):
        source = ("\ufeff" + SERIES.replace("series","样件").replace("revision","版次")
                  .replace("step","序号").replace("position_mm","累计位置（ｍｍ）").replace("\n","\r\n"))
        _,p,_ = project(source)
        self.assertEqual(sum(r["operator"]=="difference" for r in p),6)
        for col in ("step","ＳＴＥＰ","STEP","Step","step\u200b"):
            b,p,_=project(SERIES.replace("position_mm",col))
            self.assertFalse(p)
            self.assertIn(b[0]["notes"],{"DUPLICATE_COLUMN","HIDDEN_CHARACTER"})
        b,p,_=project(authored=[mapping(unit="cm")])
        self.assertEqual(b[0]["notes"],"UNIT_MISMATCH")
        self.assertFalse(p)

    def test_no_targets_from_an_unrelated_table_and_no_author_invention(self):
        _,p,_ = project(doc=DOC.replace("mm","cm"))
        self.assertFalse(any(r["finding"]=="OUTSIDE" for r in p))
        for changes in ({"refs":"3"},{"target":"1234"},{"groups":"series"},{"error":"-0.005"}):
            b,p,_ = project(authored=[mapping(**changes)])
            self.assertFalse(p)
            self.assertNotEqual(b[0]["notes"],"-")
        b,p,_ = project(authored=[mapping()])
        self.assertIn("AUTHOR_REVIEW_REQUIRED",b[0]["notes"])
        self.assertEqual(sum(r["finding"]=="OUTSIDE" for r in p),6)

    def test_editing_vs_mixed_request(self):
        for request in ("请只修改这份试验报告的标题。","请将报告标题改为“设备试验”"):
            self.assertEqual(wf.route(request+"\n附件 1\n"+DOC,[Path("trace.tsv")])[0],"SKIP")
        self.assertEqual(wf.route("改掉标题错字，再核查装配间隙。")[0],"RESEARCH")


class Stages(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.repo=self.root/"repo"
        self.run=self.root/"run"
        self.case=self.run/"case"
        for f in (*wf.CORE,*wf.EXTRA,*wf.WORKER,*wf.DECIDER,wf.QUANTITY,
                  "framework/tools/engineering_lessons.py","framework/tools/window_review.py"):
            (self.repo/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/f,self.repo/f)
        subprocess.run(["git","init","-q",self.repo],check=True)
        for ctx in (patch.object(wf,"ROOT",self.repo),redirect_stdout(StringIO()),
                    patch.object(research_providers,"retrieve",side_effect=AssertionError),
                    patch.object(research_providers,"codex_opinion",side_effect=AssertionError)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__,None,None,None)

    def start(self,off=False):
        order=self.root/"order.md"
        order.write_text(DOC+"\n"+("关闭额外咨询。" if off else "只用本地资料。")+"\n"+(DEMO/"change.md").read_text())
        attachment=self.root/"input.tsv"
        attachment.write_bytes(SERIES.replace("\n","\r\n").encode())
        self.assertEqual(wf.intake(self.run,order,[attachment],None,"public",""),0)
        self.assertFalse(list(self.run.glob("quantity-*.tsv")))
        self.assertEqual(wf.consult.info(self.run)["mode"],"off" if off else "auto")
        for f in ("first.tsv","tasks.tsv"):
            shutil.copyfile(DEMO/"records"/f,self.case/f)

    def write_map(self):
        (self.case/"quantities.tsv").write_text("\t".join(q.MAPPING)+"\n"+"\t".join(mapping().values())+"\n")

    def advance(self,stage):
        if stage in ("impact","update"):
            for f in wf.DRAFTS[wf.STAGES.index(stage)]:
                shutil.copyfile(DEMO/"records"/f,self.case/f)
        return wf.advance(self.run,stage=="join",None)

    def test_freeze_and_replay(self):
        self.start()
        self.write_map()
        self.advance("first")
        for mode in ("auto","author"):
            rec=rows(self.run/("quantity-"+mode+"-summary.tsv"))
            self.assertEqual({r["mapping"] for r in rec},{mode.upper()})
            self.assertEqual({r["boundary"] for r in rec},{"NO_TRANSFER"})
            self.assertEqual(sum(int(r["outside"]) for r in rec if r["segment"]=="1/full"),6)
        self.assertIn("  quantities.tsv",(self.case/"first.sha256").read_text())
        (self.case/"observations.tsv").write_text(SERIES.replace("Q2","Q6"))
        (self.case/"measurement-notes.md").write_text(DOC)
        self.advance("impact")
        self.assertIn("Q6",(self.run/"quantity-later-auto-basis.tsv").read_text())
        self.assertNotIn("Q6",(self.run/"quantity-auto-basis.tsv").read_text())
        self.assertIn("  observations.tsv",(self.case/"impact.sha256").read_text())
        self.advance("update")
        self.assertEqual(self.advance("join"),0)
        fake = self.run/"quantity-author-extra.tsv"
        fake.write_text("decoy")
        with self.assertRaisesRegex(ValueError,"QUANTITY_REPORT_SET_DRIFT"):
            self.advance("join")
        fake.unlink()
        for filename in ("quantity-auto-points.tsv","quantity-later-auto-summary.tsv",
                         "case/quantities.tsv","case/observations.tsv","case/measurement-notes.md","case/main.md"):
            path=self.run/filename
            old=path.read_bytes()
            path.write_bytes(old+b"x")
            with self.assertRaisesRegex(ValueError,"DRIFT|STALE_OR_MISSING"):
                self.advance("join")
            path.write_bytes(old)

    def test_no_early_or_late_insertion_off_keeps_local_arithmetic(self):
        self.start(off=True)
        (self.case/"observations.tsv").write_text(SERIES)
        with self.assertRaisesRegex(ValueError,"EARLY_LATER_FILES"):
            self.advance("first")
        (self.case/"observations.tsv").unlink()
        self.advance("first")
        self.assertTrue((self.run/"quantity-auto-summary.tsv").is_file())
        self.write_map()
        with self.assertRaisesRegex(ValueError,"LATE_DECISION_FILE"):
            self.advance("impact")
