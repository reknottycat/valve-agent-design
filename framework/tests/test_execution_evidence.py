"""Disposable independent role keys exercise the real verifier, not production enrollment."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

from test_review_board import BoardFixture, NOW, rb, rc, tsv
import next_action as na
import engineering_workflow as wf
import execution_evidence as ev


RUNNER = """from pathlib import Path
assert Path('input').read_bytes() and Path('basis').read_bytes()
Path('product').write_text('本版刀具总成路径计算结果，检查项均在约束内。',encoding='utf-8')
"""
VERIFIER = """from pathlib import Path
assert Path('product').read_text(encoding='utf-8')=='本版刀具总成路径计算结果，检查项均在约束内。'
print('bounds\\tPASS')
print('units\\tPASS')
"""


@unittest.skipUnless(Path('/usr/bin/ssh-keygen').is_file(), "needs system OpenSSH for isolated signer tests")
class Origins(BoardFixture):
    def setUp(self):
        super().setUp()
        self.prepare_task_pass()
        self.station = self.root/'test-registry'
        self.station.mkdir()
        self.write("runner.py",RUNNER)
        self.write("verifier.py",VERIFIER)
        self.threads = ["--workspace", str(self.root), "--kind","TASK","--subject","T1"]
        self.keys = {}
        self.people = []
        for code, name, role in (("P3","周工","engineer"),("P2","吴工","reviewer"),("P4","批准","approver")):
            private = self.station/code
            subprocess.run(["/usr/bin/ssh-keygen","-q","-t","ed25519","-N","","-f",str(private)],check=True)
            self.keys[code] = private
            key = " ".join(private.with_suffix(".pub").read_text().split()[:2])
            self.people.append((code,name,role,key))
        (self.station/"people.tsv").write_text(tsv(ev.IDENTITY,self.people))
        # Only the independent, admin-controlled lookup is substituted.
        shared = mock.patch.object(na,"shared_history",return_value=self.root/"test-journal.tsv")
        shared.start()
        self.addCleanup(shared.stop)
        patch = mock.patch.object(ev, "policy", side_effect=lambda name,fields:rc.table(self.station/name,fields))
        patch.start()
        self.addCleanup(patch.stop)

    def invoke(self, stage, *args, want=0):
        argv=["engineering_workflow.py","evidence",stage,str(self.records),*self.threads,*map(str,args)]
        stream=io.StringIO()
        with mock.patch.object(sys,"argv",argv),contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            code=wf.main()
        self.assertEqual(code,want,stream.getvalue())
        return stream.getvalue()

    def plan(self, issue=False, attempt="1"):
        if issue:
            self.threads[-3:] = ["ER","--subject","ER-A"]
            self.journal = self.root/"actions.tsv"
            patch = mock.patch.object(na,"shared_history", return_value=self.journal)
            patch.start()
            self.addCleanup(patch.stop)
            key, time = "ER-A-ab123", NOW.isoformat()
            refs = [self.root/f for f in ("send","ack")]
            for f in refs:
                f.write_text(key+"#1 "+f.name)
            claim, first, _ = na.claim({}, key, "周工", time, "a"*64)
            _, sent, _ = na.dispatch(claim, key, "周工", *na.evidence_refs(*refs,key,"1"), "a"*64,time)
            self.journal.write_text(na._body([first,sent]))
        self.invoke("plan","--revision","D03" if not issue else "D04","--decision","d"*64 if issue else "DIRECT",
                    "--action","ER-A-ab123" if issue else "T1","--attempt",attempt,
                    "--input","orig","--basis","basis","--checks","bounds,units",
                    "--runner",self.root/"runner.py","--verifier",self.root/"verifier.py",
                    "--executor","P3","--reviewer","P2","--approver","P4" if issue else "-")
        plans=sorted((self.records/"evidence").glob("*/plan.tsv"),key=lambda p:p.stat().st_mtime_ns)
        self.folder=plans[-1].parent
        plan=ev.one(plans[-1],ev.PLAN)
        self.ticket=(plan["id"],plan["project"],plan["kind"],plan["subject"],rc.digest(plans[-1]))
        (self.station/"active.tsv").write_text(tsv(ev.ACTIVE,[self.ticket]))

    def sign(self,phase,code):
        file=self.folder/(phase+".tsv")
        subprocess.run(["/usr/bin/ssh-keygen","-Y","sign","-f",str(self.keys[code]),
                        "-n","wf001-"+phase,str(file)],check=True,capture_output=True)

    def run_check(self):
        self.invoke("run","--tool",self.root/"runner.py")
        self.sign("run","P3")
        if hasattr(self,"journal"):
            self.invoke("check","--tool",self.root/"verifier.py",want=2)
            rows, current = na.snapshots(self.journal,None)
            _, ret, _ = na.returned(current,"ER-A-ab123","周工",self.folder/"product","OK",0,NOW.isoformat())
            self.journal.write_text(na._body([*rows,ret]))
        self.invoke("check","--tool",self.root/"verifier.py")
        self.invoke("review")

    def status(self):
        report=self.report()
        self.assertEqual(report["holdCount"],1)
        return report["tasks"][0]["status"]

    def test_verified_origin_then_changed_log(self):
        self.plan()
        self.run_check()
        self.assertEqual(self.status(),"待审")
        self.sign("review","P2")
        self.assertEqual(self.status(),"通过")
        self.invoke("inspect")
        (self.folder/"run.stderr").write_text("unexpected new evidence")
        self.assertEqual(self.status(),"待审")
        self.invoke("inspect",want=2)

    def test_same_attempt_is_spent_after_interruption_even_in_clean_copy(self):
        self.plan()
        before=(self.folder/"plan.tsv").read_bytes()
        self.invoke("run","--tool",self.root/"runner.py")
        self.folder.rename(self.root/"partial")
        self.folder.mkdir()
        (self.folder/"plan.tsv").write_bytes(before)
        detail=self.invoke("run","--tool",self.root/"runner.py",want=2)
        self.assertIn("本轮已启动",detail)
        self.assertFalse((self.folder/"product").exists())
        self.assertEqual(self.status(),"待审")

    def test_no_automatic_substitution_of_keys_or_actor(self):
        self.plan()
        self.run_check()
        self.sign("review","P3")
        self.assertEqual(self.status(),"待审")
        self.assertIn("签名",self.invoke("inspect",want=2))
        duplicate=(*self.people[1][:3],self.people[0][3])
        (self.station/"people.tsv").write_text(tsv(ev.IDENTITY,[self.people[0],duplicate]))
        self.assertIn("重复",self.invoke("inspect",want=2))

    def test_cannot_reuse_an_old_attempt_or_retry_partial(self):
        self.plan()
        self.run_check()
        self.sign("review","P2")
        first=self.folder
        self.plan(attempt="2")
        self.assertEqual(self.status(),"待审")
        for f in first.iterdir():
            if f.name!="plan.tsv":
                (self.folder/f.name).write_bytes(f.read_bytes())
        self.assertEqual(self.status(),"待审")
        self.invoke("run","--tool",self.root/"runner.py",want=2)

    def test_frozen_tool_and_registered_requirement(self):
        self.plan()
        self.write("runner.py",RUNNER+"# modified\n")
        self.invoke("run","--tool",self.root/"runner.py",want=2)
        self.assertFalse((self.folder/"run.started").exists())
        path=self.records/"tasks.tsv"
        path.write_text(path.read_text().replace("刀具复核","新的范围"))
        self.assertIn("原始要求",self.invoke("inspect",want=2))

    def test_zero_exit_with_skipped_or_missing_measurement_fails(self):
        self.write("verifier.py","print('bounds\\tPASS')\n")
        self.plan()
        self.invoke("run","--tool",self.root/"runner.py")
        self.sign("run","P3")
        self.assertIn("必验项", self.invoke("check","--tool",self.root/"verifier.py",want=2))
        self.assertIn("必验项", self.invoke("review",want=2))
        self.assertEqual(self.status(),"待审")

    def test_no_untrusted_execution_after_cancel_or_failure(self):
        self.write("runner.py",RUNNER+"raise SystemExit(7)\n")
        self.plan()
        self.invoke("run","--tool",self.root/"runner.py",want=2)
        self.sign("run","P3")
        self.invoke("check","--tool",self.root/"verifier.py",want=2)
        self.assertFalse((self.folder/"check.started").exists())
        self.assertEqual(self.status(),"待审")

    def test_issue_requires_actual_independent_close(self):
        issue=("ER-A","刀具总成","P0","T1","T1","周工","退刀仍切削","刀轴","原值",
               "缺复查","改版","检验")
        (self.records/"issues.tsv").write_text(tsv(rc.ISSUES,[issue]))
        with (self.records/"people.tsv").open("a") as f:
            f.write("P4\t批准\tapprover\n")
        events=[]
        def event(op,actor,rev,ref):
            n=len(events)+1
            events.append((f"E{n}","ER-A",f"2026-01-02T0{n}:00:00+08:00",op,actor,rev,"刀轴",ref,"说明"))
            (self.records/"events.tsv").write_text(tsv(rc.EVENTS,events))
        def state():
            return rc.issue_states(self.records,self.root,NOW)[1]["ER-A"]["state"]
        event("FOUND","P1","D03","orig")
        event("RETURN","P1","D03","ledger")
        self.plan(issue=True)
        event("CHANGE","P3","D04","result")
        event("SUBMIT","P3","D04","result,exec")
        event("ACCEPT","P2","D04","review")
        self.assertEqual(state(),"BLOCKED")
        self.run_check()
        self.sign("review","P2")
        self.assertEqual(state(),"WAIT_APPROVAL")
        event("CLOSE","P4","D04","basis")
        self.assertEqual(state(),"BLOCKED")
        self.invoke("close")
        self.sign("close","P4")
        self.assertEqual(state(),"CLOSED")
        self.assertEqual(self.report()["issues"][0]["status"],"通过")
        complete = self.journal.read_text()
        history, current = na.snapshots(self.journal,None)
        stale = dict(current["ER-A-ab123"], state="REVISION_REQUIRED")
        self.journal.write_text(na._body([*history,stale]))
        self.assertEqual(state(),"BLOCKED")
        self.journal.write_text(complete)
        event("REOPEN","P2","D04","verdict")
        self.assertEqual(state(),"REDESIGN")
        self.assertNotEqual(self.report()["issues"][0]["status"],"通过")


    def test_join_and_next_cannot_drop_a_false_pass_with_no_issue(self):
        run = self.root/"run"
        (run/"case").mkdir(parents=True)
        for name in ("impact.tsv","update.tsv","case/update.tsv"):
            (run/name).write_text("id\taudit\taction\treason\n")
        cfg={"key":"c"*64,"version":"b"*64}
        with mock.patch.object(wf,"_recorded_inputs", return_value=cfg):
            outcome=wf.collect_outcome(run,self.records,self.root,NOW,receipts={},history=[])
        self.assertEqual(outcome["engineering"]["status"],"未通过")
        item, = outcome["pending"]
        self.assertEqual(item["_state"],"BLOCKED")
        self.assertEqual(item["_dispatch"],"NO")
        self.assertIn("UNVERIFIED_COMPLETION",item["_flags"])

    def test_active_plan_does_not_accept_locally_modified_criteria(self):
        self.plan()
        file = self.folder/"plan.tsv"
        file.write_text(file.read_text().replace("bounds,units","bounds"))
        self.assertIn("派单未获授权",self.invoke("run","--tool",self.root/"runner.py",want=2))
        self.assertFalse((self.folder/"run.started").exists())
