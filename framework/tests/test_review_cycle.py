"""Isolated process counterexamples only. No engineering result or external call."""
from datetime import datetime, date, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import review_cycle as rc
import review_board as rb
import engineering_workflow as wf
import engineering_review as er


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.issue = dict(id="I",impact="bore,seal")
        self.people = {k:dict(name=k,role=k) for k in ("lead","engineer","reviewer","approver")}
        self.ev = []
        self.valid = {}
        for op, actor, ver, refs in (
            ("FOUND","lead","r1","base"),("RETURN","lead","r1","witness"),
            ("CHANGE","engineer","r2","part2"),("SUBMIT","engineer","r2","part2,checks2"),
            ("REJECT","reviewer","r2","fail2"),("CHANGE","engineer","r3","part3"),
            ("SUBMIT","engineer","r3","part3,checks3"),("ACCEPT","reviewer","r3","report3"),
            ("CLOSE","approver","r3","signed"),("REOPEN","reviewer","r3","counter"),
        ):
            i=len(self.ev)
            self.ev.append(dict(id=f"H{i}",issue="I",when=f"2025-02-01T10:{i:02}:00+08:00",actor=actor,
                    action=op,revision=ver,evidence=refs,impact="bore,seal",summary="fixture "+str(i)))
            self.valid.update({k:True for k in refs.split(",")})

    def run_to(self,n=10,**kw):
        return rc.replay(self.issue,self.ev[:n],self.people,self.valid,now=datetime(2025,3,1,tzinfo=timezone.utc),**kw)

    def test_return_then_failure_then_accepted_then_reopened(self):
        self.assertEqual([self.run_to(i)["status"] for i in range(1,11)],
                         ["待审","退回","在做","已改待复审","退回","在做","已改待复审","待审","通过","退回"])
        self.assertEqual(self.run_to(10)["revision"],"r3")
        self.assertEqual(len(self.run_to(10)["history"]),10)

    def test_author_cannot_sign_or_close_as_another_role(self):
        self.ev[8]["actor"]="engineer"
        with self.assertRaisesRegex(ValueError,"wrong role"):
            self.run_to(9)
        self.ev[8]["actor"]="approver"
        self.people["approver"]["name"]="engineer"
        with self.assertRaisesRegex(ValueError,"self-review"):
            self.run_to(9)

    def test_old_evidence_repackaged(self):
        hashes={k:k for k in self.valid}
        hashes["part3"]="part2"
        with self.assertRaisesRegex(ValueError,"no changed artifact"):
            self.run_to(9,fingerprints=hashes)
        hashes["part3"]="part3"
        hashes["report3"]="part3"
        with self.assertRaisesRegex(ValueError,"separate review"):
            self.run_to(9,fingerprints=hashes)
        hashes["report3"]="report3"
        hashes["signed"]="report3"
        with self.assertRaisesRegex(ValueError,"independent disposition"):
            self.run_to(9,fingerprints=hashes)

    def test_invalid_events(self):
        for pos,col,value in ((5,"revision","r2"),(7,"revision","r2"),(6,"impact","seal"),
                              (4,"action","CLOSE"),(6,"evidence","checks3"),(3,"when",self.ev[2]["when"]),
                              (8,"actor","reviewer"),(5,"when","2025-10-10T01:10:10+08:00")):
            with self.subTest(index=pos,field=col):
                e=self.ev[pos]
                prior=e[col]
                e[col]=value
                with self.assertRaises(ValueError):
                    self.run_to()
                e[col]=prior

    def test_lost_report_blocks_closure(self):
        self.valid["checks3"]=False
        self.assertEqual(self.run_to(9)["status"],"受阻")
        self.assertEqual(self.run_to(9)["gaps"],["checks3"])

    def test_edition_rollover_and_contract(self):
        item=dict(id="F",code="X",edition="A",source="https://example.org/catalog",text="READ",
                  application="IN_SCOPE",binding="approval",affected="line",decision="example",
                  checked="2024-10-15",effective="2010-01-01",until="2024-10-16",currency="CURRENT",use="CANDIDATE",locator="clause")
        self.assertEqual(rc.standard(item,on=date(2024,10,15))[1],[])
        self.assertEqual(rc.standard(item,on=date(2024,10,16)),("SUPERSEDED",["RECHECK_STATUS","NOT_CURRENT"]))
        item["use"]="CONTRACT"
        self.assertIn("CHECK_LOCKED_EDITION", rc.standard(item,on=date(2024,10,16))[1])
        item.update(currency="FUTURE",effective="2024-10-16",until="-",text="OFFICIAL_LIST",use="CANDIDATE")
        self.assertIn("READ_ORIGINAL", rc.standard(item,on=date(2024,10,15))[1])
        self.assertIn("NOT_CURRENT", rc.standard(item,on=date(2024,10,15))[1])

    def test_changed_or_redirected_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            f=root/"report §§.tsv"
            f.write_text("original")
            src={"s":dict(label="memo",path=f.name,sha256=rc.digest(f))}
            check=lambda:rb.inspect_sources(root,src,root/"out/index.html")[1]["s"]
            self.assertEqual(check()["state"],"有效")
            f.write_text("different")
            self.assertEqual(check()["state"],"已变更")
            self.assertFalse(check()["href"])
            f.unlink()
            self.assertEqual(check()["state"],"缺失")
            f.symlink_to(root.parent/"outside")
            with self.assertRaises(ValueError):
                check()

    def test_unprompted_and_copy_controls(self):
        for txt in ["请判断这套图纸能发到车间吗", "泵轴要换料，核对轴承定位",
                    "这个加工图请审图", "标题错字修正后核对工程图", "把齿轮改用渗碳钢并重新标注",
                    "可以拿这张图去加工吗", "复核齿轮工作图", "模型与BOM是否一致", "退回后复查齿轮装配",
                    "材料有替代品吗", "用旧标准的配合表挑选轴承精度", "先改标题错字，另核零件图", "比较两种材质并选定配合公差"]:
            with self.subTest(txt=txt):
                action,reason=wf.route(txt)
                self.assertEqual(action,"RESEARCH")
                self.assertIn("工程复审范围",reason)
        for txt in ["把原材料表译成俄文，原样保留所有数值", "只改图纸上的错别字","将公差表按原表排序", "只调整图纸的标题，不改动任何设计内容"]:
            self.assertEqual(wf.route(txt)[0],"SKIP",txt)
        self.assertIn("图样",wf.route("请核对这份零件几何", [Path("part.stp")])[1])
        self.assertFalse(wf.review_cues("BOMBER 的缩写是什么"))
        scope,note=er.plan(wf.review_cues("核对零件图"))
        self.assertIn("DRW-01",scope)
        self.assertIn("反例",note)
        self.assertNotIn("DN200",scope+note)

    def test_strict_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            f=root/"sample.html"
            tpl=root/"tpl.html"
            tpl.write_text("<script>__REVIEW_DATA__</script>")
            rb.write({"title":"</script> <b>oops</b>"},f,tpl)
            self.assertEqual(f.read_text().count("</script>"),1)

    def test_normal_start_stamps_actual_scope_and_detects_modification(self):
        # The isolated tree owns its own consultation receipts. No live decision is consumed.
        import os
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"repo"
            src = Path(wf.__file__).resolve().parents[2]
            for part in (".agents", "framework/tools", "framework/review"):
                shutil.copytree(src/part, root/part, ignore=shutil.ignore_patterns("__pycache__"))
            env = {k:v for k,v in os.environ.items() if k not in ("GIT_DIR","GIT_WORK_TREE","GIT_COMMON_DIR")}
            subprocess.run(["git", "init", "-q", root], cwd=tmp, env=env, check=True)
            entry = root / "framework/tools/engineering_workflow.py"
            def run(*args):
                return subprocess.run([sys.executable, "-IB", entry, *args], cwd=tmp, env=env,
                                      text=True, capture_output=True)
            ask = Path(tmp)/"request.txt"
            ask.write_text("这张泵轴图纸能直接发到车间吗？")
            folder = Path(tmp)/"case"
            job = run("start", folder, ask)
            self.assertEqual(job.returncode, 0, job.stderr)
            self.assertIn("ENGINEERING_REVIEW ", job.stdout)
            self.assertIn("DRW-01", (folder/"review-scope.tsv").read_text())
            self.assertIn("反例", (folder/"instructions.md").read_text())
            self.assertIn("auto", (folder/"consult.tsv").read_text())
            self.assertEqual(ask.read_bytes(), (folder/"case/main.md").read_bytes())
            with (root/"framework/review/engineering-review.md").open("a") as f:
                f.write("modified\n")
            drift = run("record", folder)
            self.assertEqual(drift.returncode, 2)
            self.assertIn("REVIEW_SCOPE_DRIFT", drift.stderr)
            with (folder/"review-scope.tsv").open("a") as f:
                f.write("modified\n")
            self.assertIn("INPUT_DRIFT", run("record", folder).stderr)
            other = Path(tmp)/"copy_only"
            ask.write_text("只改图纸标题错别字")
            self.assertIn("SKIP", run("start", other, ask).stdout)
            self.assertFalse((other/"review-scope.tsv").exists())

    def test_outdated_future_label_on_implementation_day(self):
        item = dict(id="f", code="x", edition="T", source="https://example.org", locator="q",
                    text="OFFICIAL_LIST", checked="2025-01-01", effective="2025-01-01", until="-",
                    currency="FUTURE", use="CONTEXT", application="EXCLUDED",
                    binding="-", affected="material", decision="test")
        self.assertIn("RECHECK_STATUS",rc.standard(item,on=date(2025,1,1))[1])


RECORDS = {
    "people.tsv": "id\tname\trole\n"
                  "lead\t主线技术复核\tlead\n"
                  "eng\tB 窗口工艺\tengineer\n"
                  "rev\t内部交叉预查\treviewer\n"
                  "app\t技术部批准\tapprover\n",
    "issues.tsv": "id\ttitle\tlevel\ttask\treturnTo\towner\tcause\timpact\tbefore\t"
                  "blocker\tnext\taccept\n"
                  "I1\t左端第 8 孔干涉\tP0\tJ\tD\tB 工艺\t同一根因\t装夹,余料\t旧值\t"
                  "缺同版实测\t按原问题号改版\t独立复审签认\n",
    "tasks.tsv": "id\ttitle\towner\tstatus\twork\tinputs\toutputs\tblocker\tnext\t"
                 "recipient\taccept\tupdated\tdepends\tlinks\n"
                 "J\t汇合\t主线 · 研发协调\t待审\t汇合\t原件\t记录\t缺实测\t按原问题号答复\t"
                 "独立工程师\t签认\t2026-01-05T10:00:00+08:00\t-\t-\n",
    "sources.tsv": "id\tlabel\tpath\tsha256\n",
}


def write_records(folder, events, sources, workspace):
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in RECORDS.items():
        if name == "sources.tsv":
            rows = "id\tlabel\tpath\tsha256\n"
            for key, label in sources.items():
                rows += key + "\t" + label + "\t" + key + ".txt\t" + rc.digest(workspace / (key + ".txt")) + "\n"
            body = rows
        (folder / name).write_text(body, encoding="utf-8")
    (folder / "events.tsv").write_text(events, encoding="utf-8")


class NextStepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.records = self.root / "records"
        for key in ("s1", "s2", "s3", "s4", "s5", "s6", "s7"):
            (self.root / (key + ".txt")).write_text(key)
        self.events = ("id\tissue\twhen\taction\tactor\trevision\timpact\tevidence\tsummary\n"
                       "E1\tI1\t2026-01-01T10:00:00+08:00\tFOUND\tlead\tr1\t装夹,余料\ts1\t发现\n"
                       "E2\tI1\t2026-01-02T10:00:00+08:00\tRETURN\tlead\tr1\t装夹,余料\ts2\t退回\n"
                       "E3\tI1\t2026-01-03T10:00:00+08:00\tCHANGE\teng\tr2\t装夹,余料\ts3\t改版\n"
                       "E4\tI1\t2026-01-04T10:00:00+08:00\tSUBMIT\teng\tr2\t装夹,余料\ts3,s4\t交回\n")
        write_records(self.records, self.events, {"s1": "原件", "s2": "反例",
                                                  "s3": "改件", "s4": "影响复查"}, self.root)

    def test_submitted_waits_for_a_reviewer_and_not_for_the_designer(self):
        issues, states = rc.issue_states(self.records, self.root)
        step = states["I1"]
        self.assertEqual(step["state"], "WAIT_REVIEW")
        self.assertEqual(step["dispatch"], "NO")
        self.assertEqual(step["owner"], "内部交叉预查")
        self.assertNotEqual(step["owner"], "B 窗口工艺")
        self.assertIn("I1", issues)

    def test_missing_acceptance_condition_cannot_be_skipped(self):
        text = (self.records / "issues.tsv").read_text(encoding="utf-8")
        (self.records / "issues.tsv").write_text(text.replace("独立复审签认", "-"), encoding="utf-8")
        _, states = rc.issue_states(self.records, self.root)
        self.assertIn("MISSING_ACCEPT", states["I1"]["flags"])
        self.assertEqual(states["I1"]["dispatch"], "NO")

    def test_missing_evidence_blocks_the_item(self):
        (self.root / "s4.txt").unlink()
        _, states = rc.issue_states(self.records, self.root)
        self.assertEqual(states["I1"]["state"], "BLOCKED")
        self.assertIn("s4", states["I1"]["resume_if"])

    def test_two_returns_keep_one_issue_number(self):
        events = self.events.replace(
            "E4\tI1\t2026-01-04T10:00:00+08:00\tSUBMIT\teng\tr2\t装夹,余料\ts3,s4\t交回\n",
            "E4\tI1\t2026-01-04T10:00:00+08:00\tSUBMIT\teng\tr2\t装夹,余料\ts3,s4\t交回\n"
            "E5\tI1\t2026-01-05T10:00:00+08:00\tREJECT\trev\tr2\t装夹,余料\ts5\t仍不通过\n")
        write_records(self.records, events, {"s1": "原件", "s2": "反例", "s3": "改件",
                                             "s4": "影响复查", "s5": "复审报告"}, self.root)
        _, states = rc.issue_states(self.records, self.root)
        self.assertEqual(states["I1"]["state"], "REDESIGN")
        self.assertEqual(states["I1"]["owner"], "B 工艺")
        self.assertEqual(states["I1"]["dispatch"], "YES")

    def test_close_then_reopen_returns_to_the_designer(self):
        events = self.events + (
            "E5\tI1\t2026-01-05T10:00:00+08:00\tACCEPT\trev\tr2\t装夹,余料\ts5\t通过复核\n"
            "E6\tI1\t2026-01-06T10:00:00+08:00\tCLOSE\tapp\tr2\t装夹,余料\ts6\t批准\n"
            "E7\tI1\t2026-01-07T10:00:00+08:00\tREOPEN\trev\tr2\t装夹,余料\ts7\t出现反例\n")
        write_records(self.records, events, {"s1": "原件", "s2": "反例", "s3": "改件",
                                             "s4": "影响复查", "s5": "复审报告",
                                             "s6": "签认", "s7": "新反例"}, self.root)
        _, states = rc.issue_states(self.records, self.root)
        self.assertEqual(states["I1"]["state"], "REDESIGN")
        self.assertEqual(states["I1"]["owner"], "B 工艺")

    def test_three_refreshes_produce_the_same_next_step(self):
        first = rc.issue_states(self.records, self.root)[1]
        second = rc.issue_states(self.records, self.root)[1]
        third = rc.issue_states(self.records, self.root)[1]
        self.assertEqual(first, second)
        self.assertEqual(second, third)
        self.assertEqual(sorted(p.name for p in self.records.iterdir()),
                         ["events.tsv", "issues.tsv", "people.tsv", "sources.tsv", "tasks.tsv"])


class AppendixRoleTests(unittest.TestCase):
    """Roles, order and the old ledger of the correction loop. Appended cases."""

    def setUp(self):
        self.issue = dict(id="I", impact="bore,seal", owner="设计工程师", task="J",
                          accept="独立复审签认", next="按原问题号改版", blocker="缺实测")
        self.people = {k: dict(name=k, role=k)
                       for k in ("lead", "engineer", "reviewer", "approver")}
        self.valid = {}
        self.ev = []
        for op, actor, ver, refs in (
            ("FOUND", "lead", "r1", "base"), ("RETURN", "lead", "r1", "witness"),
            ("CHANGE", "engineer", "r2", "part2"), ("SUBMIT", "engineer", "r2", "part2,checks2"),
            ("REJECT", "reviewer", "r2", "fail2"), ("CHANGE", "engineer", "r3", "part3"),
            ("SUBMIT", "engineer", "r3", "part3,checks3"), ("ACCEPT", "reviewer", "r3", "report3"),
            ("CLOSE", "approver", "r3", "signed"), ("REOPEN", "reviewer", "r3", "counter"),
        ):
            i = len(self.ev)
            self.ev.append(dict(id=f"H{i}", issue="I", when=f"2025-02-01T10:{i:02}:00+08:00",
                    actor=actor, action=op, revision=ver, evidence=refs,
                    impact="bore,seal", summary="fixture " + str(i)))
            self.valid.update({k: True for k in refs.split(",")})

    def run_to(self, n=10, **kw):
        return rc.replay(self.issue, self.ev[:n], self.people, self.valid,
                         now=datetime(2025, 3, 1, tzinfo=timezone.utc), **kw)

    def step(self, n=10, **kw):
        return rc.next_step(self.issue, self.run_to(n, **kw),
                            tasks={"J": dict(owner="主线协调", depends="-")}, people=self.people)

    def simple(self, *dispositions):
        """A minimal loop: FOUND, CHANGE, SUBMIT and the dispositions asked for."""
        plan = [("FOUND", "lead", "r1", "base"),
                ("RETURN", "lead", "r1", "witness"),
                ("CHANGE", "engineer", "r2", "part2"),
                ("SUBMIT", "engineer", "r2", "part2,checks2")]
        for op in dispositions:
            if op in ("ACCEPT", "REJECT"):
                plan.append((op, "reviewer", "r2", "report3" if op == "ACCEPT" else "fail2"))
            else:
                plan.append((op, "approver", "r2", "signed"))
        events, valid = [], {}
        for i, (op, actor, ver, refs) in enumerate(plan):
            events.append(dict(id=f"S{i}", issue="I", when=f"2025-02-01T11:{i:02}:00+08:00",
                    actor=actor, action=op, revision=ver, evidence=refs,
                    impact="bore,seal", summary="fixture " + str(i)))
            valid.update({k: True for k in refs.split(",")})
        return events, valid

    def test_two_returns_keep_one_issue_number(self):
        self.assertEqual({e["issue"] for e in self.ev}, {"I"})
        self.assertEqual(self.run_to(5)["action"], "REJECT")
        step = self.step(5)
        self.assertEqual(step["state"], "REDESIGN")
        self.assertEqual(step["owner"], "设计工程师")
        self.assertEqual(step["dispatch"], "YES")

    def test_repacked_evidence_cannot_pass(self):
        prior = self.ev[6]["evidence"]
        self.ev[6]["evidence"] = "part3"
        try:
            with self.assertRaisesRegex(ValueError, "fresh impact check"):
                self.run_to(7)
        finally:
            self.ev[6]["evidence"] = prior
        hashes = {k: k for k in self.valid}
        hashes["part3"] = "part2"
        with self.assertRaisesRegex(ValueError, "no changed artifact"):
            self.run_to(7, fingerprints=hashes)

    def test_close_then_reopen_goes_back_to_the_original_owner(self):
        self.assertEqual(self.run_to(9)["action"], "CLOSE")
        step = self.step(10)
        self.assertEqual(step["state"], "REDESIGN")
        self.assertEqual(step["owner"], "设计工程师")

    def test_the_author_cannot_accept_reject_or_close(self):
        for dispositions, role in ((("REJECT",), "reviewer"), (("ACCEPT",), "reviewer"),
                                   (("ACCEPT", "CLOSE"), "approver")):
            with self.subTest(disposition="+".join(dispositions)):
                events, valid = self.simple(*dispositions)
                people = {k: dict(name=k, role=k)
                          for k in ("lead", "engineer", "reviewer", "approver")}
                people[role]["name"] = "engineer"
                with self.assertRaisesRegex(ValueError, "self-review"):
                    rc.replay(self.issue, events, people, valid,
                              now=datetime(2025, 3, 1, tzinfo=timezone.utc))

    def test_only_a_reviewer_can_accept_or_reject(self):
        for op in ("ACCEPT", "REJECT"):
            with self.subTest(disposition=op):
                events, valid = self.simple(op)
                events[-1]["actor"] = "lead"
                with self.assertRaisesRegex(ValueError, "wrong role"):
                    rc.replay(self.issue, events, self.people, valid,
                              now=datetime(2025, 3, 1, tzinfo=timezone.utc))

    def test_only_an_approver_can_close(self):
        events, valid = self.simple("ACCEPT", "CLOSE")
        events[-1]["actor"] = "reviewer"
        with self.assertRaisesRegex(ValueError, "wrong role"):
            rc.replay(self.issue, events, self.people, valid,
                      now=datetime(2025, 3, 1, tzinfo=timezone.utc))

    def test_an_old_ledger_without_the_candidate_table_replays_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            records = root / "records"
            for key in ("s1", "s2", "s3", "s4"):
                (root / (key + ".txt")).write_text(key, encoding="utf-8")
            events = ("id\tissue\twhen\taction\tactor\trevision\timpact\tevidence\tsummary\n"
                      "E1\tI1\t2026-01-01T10:00:00+08:00\tFOUND\tlead\tr1\t装夹,余料\ts1\t发现\n"
                      "E2\tI1\t2026-01-02T10:00:00+08:00\tRETURN\tlead\tr1\t装夹,余料\ts2\t退回\n"
                      "E3\tI1\t2026-01-03T10:00:00+08:00\tCHANGE\teng\tr2\t装夹,余料\ts3\t改版\n"
                      "E4\tI1\t2026-01-04T10:00:00+08:00\tSUBMIT\teng\tr2\t装夹,余料\ts3,s4,s2\t交回\n")
            write_records(records, events, {"s1": "原件", "s2": "反例", "s3": "改件",
                                             "s4": "影响复查"}, root)
            _, states = rc.issue_states(records, root)
            step = states["I1"]
            self.assertEqual(step["state"], "WAIT_REVIEW")
            self.assertEqual(step["dispatch"], "NO")
            self.assertEqual(step["flags"], "-")
            self.assertNotIn("candidates.tsv", [p.name for p in records.iterdir()])
            (records / "gates.tsv").write_text("id\tgate\nG1\tCOUNTEREXAMPLE_NOT_RERUN\n",
                                               encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hard gates require candidates"):
                rc.issue_states(records, root)

    def test_previous_author_cannot_submit_another_authors_revision(self):
        self.people["new"] = dict(name="new", role="engineer")
        self.ev[5]["actor"] = "new"
        with self.assertRaisesRegex(ValueError, "no matching correction"):
            self.run_to(7)
        self.ev[6]["actor"] = "new"
        log = self.run_to(7)
        roster = {"alternate": dict(name="engineer", role="reviewer")}
        step = rc.next_step(self.issue, log, people=roster)
        self.assertEqual(step["owner"], "-")
        self.assertIn("NO_REVIEWER", step["flags"])

    def test_waiting_approval_is_never_dispatchable(self):
        approval = self.step(8)
        self.assertEqual(approval["dispatch"], "NO")
        self.assertEqual(approval["state"], "WAIT_APPROVAL")
        self.issue["accept"] = "-"
        with self.assertRaisesRegex(ValueError, "missing acceptance condition"):
            self.run_to(9)

    def test_blocked_return_route_stops_work_not_independent_review(self):
        self.issue.update(returnTo="B", next="先核装夹图，待获准后试切")
        tasks = {"J":dict(depends="A,B,C"), "B":dict(depends="D", status="受阻",
                 blocker="缺实机信息", next="补装夹数据")}
        step = rc.next_step(self.issue, self.run_to(5), tasks, self.people)
        self.assertEqual(step["depends"], "D")
        self.assertEqual(step["event"], "H4")
        self.assertIn("TASK_BLOCKED", step["flags"])
        self.assertIn("先核装夹图", step["action"])
        self.assertIn("缺实机信息", step["resume_if"])
        self.assertEqual(step["dispatch"], "NO")
        review = rc.next_step(self.issue, self.run_to(7), tasks, self.people)
        self.assertEqual(review["state"], "WAIT_REVIEW")
        self.assertNotIn("TASK_BLOCKED", review["flags"])
