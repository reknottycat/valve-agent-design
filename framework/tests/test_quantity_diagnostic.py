"""Public offline controls. No actual research, network, model or shared ledger."""
from contextlib import redirect_stdout
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"framework/tools"))
import engineering_workflow as wf
import quantity_review as q
import research_providers as providers

DEMO = ROOT/"research/wf-001/entry"
DATA = ("样件\t版次\t序号\t位置（ｍｍ）\r\n"
        "C6\tR17\t1\t12.116\r\nC6\tR17\t2\t20.328\r\n"
        "C6\tR17\t3\t28.450\r\nC6\tR17\t4\t36.572\r\n")
DOC = "R17 采集的坐标，每步目标为 8 ± 0.010 mm。读数绝对误差上界为 0.002 mm。"


def read(path):
    return list(csv.DictReader(StringIO(path.read_text()),delimiter="\t"))


class Blocked(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root/"repo"
        for name in (*wf.CORE,*wf.EXTRA,*wf.WORKER,*wf.DECIDER,wf.QUANTITY,wf.DIAGNOSTIC):
            path = self.repo/name
            path.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(ROOT/name,path)
        subprocess.run(["git","init","-q",self.repo],check=True)
        self.out = StringIO()
        for ctx in (patch.object(wf,"ROOT",self.repo),redirect_stdout(self.out),
                    patch.object(providers,"retrieve",side_effect=AssertionError),
                    patch.object(providers,"codex_opinion",side_effect=AssertionError)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__,None,None,None)
        self.job = self.root/"job"
        self.case = self.job/"case"
        self.order = self.root/"order.md"
        self.archive = self.job/"preflight-blocked"
        self.ledger = self.repo/".git/wf001-consult"

    def start(self,claim="步进 8.212 mm。",raw=DATA,doc=DOC,off=False):
        self.order.write_text(("关闭额外咨询。\n" if off else "")+doc+"\n"+(DEMO/"change.md").read_text())
        src = self.root/"original.tsv"
        src.write_bytes(raw.encode("utf-8-sig"))
        wf.intake(self.job,self.order,[src],None,"demo","")
        self.rows = (DEMO/"records/first.tsv").read_text().splitlines()
        self.rows[2] += claim
        self.draft = ("\r\n".join(self.rows)+"\r\n").encode()
        (self.case/"first.tsv").write_bytes(self.draft)
        shutil.copyfile(DEMO/"records/tasks.tsv",self.case/"tasks.tsv")
        self.rejected = self.archive/sha256(self.draft).hexdigest()

    def snapshot(self):
        return {p:p.read_bytes() for directory in (self.job,self.ledger)
                for p in directory.rglob("*") if p.is_file() and self.archive not in p.parents}

    def reject(self,message="UNSOURCED_QUANTITY"):
        before = self.snapshot()
        with patch.object(wf,"research",side_effect=AssertionError), self.assertRaisesRegex(ValueError,message):
            wf.advance(self.job,False,None)
        self.assertEqual(self.snapshot(),before)
        self.assertFalse((self.job/"first.pin").exists())
        self.assertFalse((self.case/"first.sha256").exists())
        self.assertFalse(list(self.job.glob("quantity-*.tsv")))

    def test_provenance_with_exact_unicode_positions_budget_and_no_transfer(self):
        self.start("原表 20.328 mm，差为 8.212 mm，偏差 +0.212 mm。同值 8.122 mm。"
                   "错号 −20.328 mm，错量纲 20.328 N。无据 60.123 mm。原标 160.0 mm。")
        self.assertEqual(wf.consult.info(self.job)["state"],"REQUESTED")
        self.reject()
        issues = read(self.rejected/"issues.tsv")
        self.assertEqual([r["possible_source"] for r in issues],
                         ["TABLE_CELL","DERIVED","DERIVED","AMBIGUOUS","UNRESOLVED","UNRESOLVED",
                          "UNRESOLVED","TEXT_FORMAT"])
        self.assertEqual(issues[3]["match_count"],"2")
        self.assertEqual(issues[4]["opposite_sign"],"1")
        self.assertEqual(issues[5]["other_unit"],"1")
        for r in issues:
            self.assertEqual(r["status"],"BLOCKED")
            self.assertEqual(r["boundary"],"NO_TRANSFER")
            text = self.rows[int(r["line"])-1]
            self.assertEqual(text[int(r["column_start"])-1:int(r["column_end"])],r["literal"])
        self.assertEqual((self.rejected/"first.tsv").read_bytes(),self.draft)
        self.assertIn("difference.deviation",(self.rejected/"matches.tsv").read_text())
        self.assertIn("OUTSIDE",(self.rejected/"quantity-auto-points.tsv").read_text())
        self.assertFalse(list(self.ledger.glob("*/*.lookup*")))
        with self.assertRaisesRegex(ValueError,"UNFINISHED first"):
            wf.advance(self.job,True,None)

    def test_exact_repeat_and_tampering_are_never_overwritten(self):
        self.start()
        self.reject()
        self.reject()
        self.assertEqual(list(self.archive.iterdir()),[self.rejected])
        self.assertIn("RECHECKED",self.out.getvalue())
        for name in ("main.md","first.tsv","matches.tsv","quantity-auto-points.tsv","snapshot.sha256"):
            path = self.rejected/name
            initial = path.read_bytes()
            path.write_bytes(initial+b"x")
            self.out.truncate(0)
            self.out.seek(0)
            self.reject()
            self.assertIn("PREFLIGHT_SNAPSHOT_DRIFT",self.out.getvalue())
            self.assertEqual(path.read_bytes(),initial+b"x")
            path.write_bytes(initial)

    def test_invalid_structure_and_unsealed_later_inputs(self):
        self.start()
        (self.case/"first.tsv").write_bytes(self.draft.replace(b"Datum\tbase",b"Datum\tfake"))
        with patch.object(q,"review",side_effect=AssertionError):
            self.reject()
            (self.case/"first.tsv").write_bytes(self.draft)
            (self.case/"tasks.tsv").write_text("bad\n")
            self.reject()
            (self.case/"later.md").write_text("premature")
            self.reject("EARLY_LATER_FILES")
        self.assertFalse(self.archive.exists())

    def test_disabled_consultation_is_respected_and_author_mapping_is_ignored(self):
        self.start("未给定原点时假定偏差为 4.116 mm。",off=True)
        self.assertEqual(wf.consult.info(self.job)["state"],"OFF")
        (self.case/"quantities.tsv").write_text("\t".join(q.MAPPING)+"\n"+
            "original.tsv\t位置（ｍｍ）\t序号\t样件,版次\tposition\tmm\t0\t0\t0\t0.002\t8\t0.010\t8\t0.010\t1\n")
        self.reject()
        self.assertEqual(read(self.rejected/"issues.tsv")[0]["possible_source"],"UNRESOLVED")
        self.assertFalse(list(self.rejected.glob("*author*")))
        self.assertFalse(self.ledger.exists())

    def test_unit_in_header_without_ordinal_is_only_a_cell_candidate(self):
        self.start("读数 3.887 mm。","diameter_mm\n3.887\n")
        self.reject()
        self.assertEqual(read(self.rejected/"issues.tsv")[0]["possible_source"],"TABLE_CELL")
        self.assertEqual(read(self.rejected/"matches.tsv")[0]["sample"],"-")
        self.assertIn("NEED_UNIQUE_AXIS",(self.rejected/"quantity-auto-basis.tsv").read_text())

    def test_nonfinite_and_duplicate_columns_are_not_proof(self):
        self.start("3.887 mm。","step\tposition_mm\tＰＯＳＩＴＩＯＮ_mm\n1\t3.887\tNaN\n")
        self.reject()
        self.assertEqual(read(self.rejected/"issues.tsv")[0]["possible_source"],"UNRESOLVED")
        self.assertIn("DUPLICATE_COLUMN",(self.rejected/"quantity-auto-basis.tsv").read_text())

    def test_symlink_and_changed_worker_cannot_redirect_or_recalculate(self):
        self.start()
        target=self.root/"other"
        target.mkdir()
        self.archive.symlink_to(target,target_is_directory=True)
        self.reject()
        self.assertFalse(list(target.iterdir()))
        self.assertIn("REDIRECTED_PREFLIGHT_DIRECTORY",self.out.getvalue())
        self.archive.unlink()
        (self.repo/wf.DIAGNOSTIC).write_text("raise AssertionError()")
        self.reject("QUANTITY_WORKER_DRIFT")
        self.assertFalse(self.archive.exists())

    def test_supported_claim_stays_on_normal_path(self):
        self.start("按工单 160 mm。",off=True)
        self.assertEqual(wf.advance(self.job,False,None),0)
        self.assertTrue((self.job/"first.pin").is_file())
        self.assertTrue((self.job/"quantity-auto-points.tsv").is_file())
        self.assertFalse(self.archive.exists())
