"""Public workflow regressions. Fake only transports, and never reach the network or a model."""
import contextlib
import csv
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT=Path(__file__).resolve().parents[2]
DEMO=ROOT/"research/wf-001/entry"
sys.path.insert(0,str(ROOT/"framework/tools"))
import engineering_workflow as wf
import drawing_gate
import engineering_lessons as lessons
import manufacturing_review as process
import research_sources as sources
import research_actions as worker
import research_providers as provider
import research_originals as originals
import research_scope as scope
import process_planning as planning
import scientific_research as sr
import window_review as windows


def seq(n=10):
    return ("series\trevision\tstep\ttemp_C\n"+"".join(
        f"one\tR1\t{i+1}\t{max(12-i,4)}\n" for i in range(n))).encode()


def path_data():
    return ("\t".join(process.HEADER)+"\n"
            "A\tR0\tin\tcollet\tsolid\t-50\t30\t-17\t-12\t7\t1\t0\t7\t6\ttest\n"
            "A\tR0\tin\tprobe\tsolid\t-50\t30\t-12\t0\t4\t1\t0\t7\t6\ttest\n").encode()


class Trial(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w=Path(tmp.name)
        self.repo=self.w/"repo"
        self.job=self.w/"job"
        self.fixture=self.w/"order.md"
        self.fixture.write_text((DEMO/"change.md").read_text())
        env=patch.dict(os.environ,WF_CONSULT="off",WF_PUBLIC_LOOKUP="off",WF_RESEARCH_LIBRARY="/not-the-library")
        env.start();self.addCleanup(env.stop)
        for name in ("GIT_DIR","GIT_WORK_TREE","GIT_COMMON_DIR"):
            os.environ.pop(name,None)
        for f in (*wf.CORE,*wf.EXTRA,*wf.WORKER,"framework/tools/manufacturing_review.py",
                  "framework/tools/engineering_lessons.py","framework/tools/window_review.py",
                  "framework/tools/process_planning.py"):
            (self.repo/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/f,self.repo/f)
        subprocess.run(["git","init","-q",self.repo],check=True)
        self.home=self.repo/".git/wf001-consult"
        self.home.mkdir()
        self.log=StringIO()
        raw=json.dumps({"message":{"items":[{"DOI":"10.1234/sample","title":["Preload and bearings"]}]}}).encode()
        self.public=Mock(side_effect=lambda tags: (*provider.select(tags),raw))
        self.model=Mock(side_effect=lambda tags: (provider.method_question(tags),"Codex test double","Consider another boundary."))
        for hook in (patch.object(wf,"ROOT",self.repo),patch.object(provider,"retrieve",self.public),
                     patch.object(provider,"codex_opinion",self.model),patch.object(provider,"build_opener",side_effect=AssertionError),
                     contextlib.redirect_stdout(self.log)):
            hook.__enter__()
            self.addCleanup(hook.__exit__,None,None,None)

    def write(self,name,data):
        f=self.w/name
        f.write_bytes(data)
        return f

    def reviewed_fixture(self):
        # Exercise the real gate with the two-round offline drawing evidence.
        # Only the site identity and verdict are test doubles.
        with patch.object(sys,'path',[str(Path(__file__).parent),*sys.path]):
            from test_drawing_gate import Draw
        fixture=Draw()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        return dict(drawing_review=fixture.root,drawing_revision='V1')

    def start(self,prefix="",files=(),name="job",mode="off",*,reviewed=False):
        self.fixture.write_text(prefix+"\n"+(DEMO/"change.md").read_text())
        self.job=self.w/name
        opts=self.reviewed_fixture() if reviewed else {}
        self.assertEqual(wf.intake(self.job,self.fixture,files,mode,"demo","",**opts),0)
        if reviewed:self.assertTrue((self.job/drawing_gate.PIN).is_file())
        self.case=self.job/"case"
        self.assertTrue(self.case.is_dir())

    def record(self,*stages):
        for stage in stages:
            for f in wf.DRAFTS[stage]:
                shutil.copyfile(DEMO/"records"/f,self.case/f)
            wf.advance(self.job,False,"off")

    @property
    def results(self):
        return worker.table(self.job/"research-1/results.tsv")

    def test_ordinary_auto_only_sends_safe_vocabulary_and_shares_slots(self):
        self.ref=self.write("authority.txt",b"Bearing load deflection constraint support dimensions.\n")
        root=self.w/"refs";root.mkdir();self.ref.rename(root/self.ref.name)
        sources.register(self.home/"library.tsv",[(root,"R1",None)])
        self.start("部门代号 PRIVATE_90437。", [self.write("extra.txt","本次关闭咨询。\n".encode())])
        self.model.assert_not_called()
        self.record(0)
        self.public.assert_called_once()
        self.model.assert_called_once()
        self.assertTrue({"PASSAGE","LEAD","OPINION"}<={r["status"] for r in self.results})
        self.assertIn("UNAUTHORIZED_OFF_IGNORED",self.log.getvalue())
        question=(self.job/"research-1/method.txt").read_text()
        for private in ("PRIVATE_90437","轴承座 A","195 mm","附件",str(self.w),"extra.txt"):
            self.assertNotIn(private,question)
            self.assertNotIn(private,provider.select(self.public.call_args.args[0])[1])
        self.assertEqual(len(list(self.job.glob("lookup-*.txt"))),2)
        self.assertEqual(worker.perform(wf,self.job,1),"ALREADY_ATTEMPTED")
        self.assertIn("CITE_WITH_DECISION",self.log.getvalue())
        before=worker.draft_links(self.job)
        self.assertTrue(before and all(s=="MISSING_OR_DUPLICATE" for _,_,s in before))
        self.record(1,2)
        self.assertIn("PENDING_REVIEW",(self.job/"lesson-review.tsv").read_text())
        wf.advance(self.job,True,None)
        self.assertIn("PENDING_DECISION",self.log.getvalue())
        self.assertIn("CANDIDATE_ONLY",(self.job/"lessons.tsv").read_text())
        (root/self.ref.name).write_text("changed")
        self.assertIn("BLOCKED_SOURCE_DRIFT",worker.review(wf,self.job,1))
        old=self.job
        self.start("部门代号 PRIVATE_90437。",[self.w/"extra.txt"],"copy","auto")
        self.assertEqual(wf.consult.info(self.job)["state"],"REUSE")
        self.assertEqual(wf.consult.info(self.job)["previous"],str(old.resolve()))
        self.record(0)
        self.assertIn("RESEARCH_RECHECK",self.log.getvalue())
        self.assertIn("BLOCKED_SOURCE_DRIFT",self.log.getvalue())
        self.model.assert_called_once()
        self.public.assert_called_once()
        self.assertFalse((self.job/"research-1").exists())

    def test_channel_control_and_local_only(self):
        for i,(text,p,m) in enumerate([("本次不要联网查询。",False,True),("请禁用次级模型咨询。",True,False),
                                        ("这次只使用本地资料。",False,False),("本次禁止联网。",False,False)]):
            with self.subTest(text=text):
                self.public.reset_mock();self.model.reset_mock()
                self.fixture.write_text(text+"\n"+(DEMO/"change.md").read_text())
                self.job=self.w/f"job{i}"
                self.case=self.job/"case"
                wf.intake(self.job,self.fixture,[],"auto",f"case{i}","")
                self.record(0)
                self.assertEqual((self.public.called,self.model.called),(p,m))
                self.assertEqual(sum(r["status"]=="USER_DISABLED" for r in self.results),2-int(p)-int(m))

    def test_user_off_keeps_manufacturing_and_recheck_without_adapters(self):
        self.start("本次关闭额外咨询。请制定加工工序。",[self.write("motion.tsv",path_data())],mode="auto",reviewed=True)
        self.record(0,1,2)
        wf.advance(self.job,True,None)
        self.assertIn("GEOMETRIC_CONFLICT",(self.job/"process.tsv").read_text())
        self.assertIn("CONSULT OFF OPINIONS 0 NOT_CONSULTED",self.log.getvalue())
        self.assertFalse((self.job/"research-1").exists())
        self.assertFalse(list(self.home.iterdir()))
        self.public.assert_not_called();self.model.assert_not_called()

    def test_no_transport_for_verified_measured_conflict_or_no_change(self):
        ref=self.write("e.txt",b"unambiguous prior test\n")
        cards=[("a","Bend","covered"),("b","Seat","measured_only"),("c","Catch","conflict"),
               ("d","Place","no_change")]
        index=("\t".join(sr.INDEX.split())+"\n"+"".join(
            f"{key}\t{node}\tbody\tr1\tdry\tpractice\t{state}\te.txt\t{sources.sha(ref.read_bytes())}\tprior test\toption\n"
            for key,node,state in cards))
        self.start(files=[self.write("index.tsv",index.encode()),ref])
        self.record(0)
        self.assertEqual(self.results[0]["status"],"NO_LOOKUP")
        states={r["state"] for r in worker.table(self.job/"research-1/plan.tsv")}
        self.assertEqual(states,{"REUSE_EVIDENCE","NEEDS_MEASUREMENT","BLOCKED_CONFLICT","NO_DECISION_CHANGE"})
        self.model.assert_not_called();self.public.assert_not_called()
        self.assertFalse(list(self.job.glob("lookup-*.txt")))
        fake=index.replace(sources.sha(ref.read_bytes()),"a"*64).encode()
        queries,decisions=worker.questions(self.job,[(self.w/"index.tsv",fake),(ref,ref.read_bytes())],"input-")
        self.assertFalse(queries)
        self.assertIn("UNVERIFIED_COVERAGE",{r[1] for r in decisions})

    def test_unavailable_sources_are_not_user_disable_or_success(self):
        self.public.side_effect=TimeoutError("private text")
        self.model.side_effect=ValueError("CODEX_CHATGPT_SIGNIN_UNAVAILABLE")
        self.start()
        self.record(0,1,2)
        wf.advance(self.job,True,None)
        self.assertEqual([r["status"] for r in self.results],["NO_LIBRARY","BLOCKED","BLOCKED"])
        self.assertEqual([r["note"] for r in self.results][-2:],["TimeoutError","CODEX_CHATGPT_SIGNIN_UNAVAILABLE"])
        self.assertFalse((self.job/"opinion-1.md").exists())
        self.assertIn("OPINIONS 0 NOT_CONSULTED",self.log.getvalue())
        self.assertNotIn("private text",self.log.getvalue())
        d = self.home/wf.consult.info(self.job)["key"]
        self.assertEqual(worker.ledger.budget.read(d)[0]["state"], "TOOL_UNAVAILABLE")
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="revisit",issue=None,
                                       evidence=self.write("more.tsv",seq())), "AWAIT_PREVIOUS 1")
        self.assertEqual(worker.ledger.budget.read(d)[0]["state"], "TOOL_UNAVAILABLE")
        (self.job/"research-1/results.tsv").write_text("invented pass")
        with self.assertRaisesRegex(ValueError,"RESULT_DRIFT"):
            worker.review(wf,self.job,1)
        self.assertEqual(worker.ledger.budget.read(d)[0]["state"], "SUMMARY_DRIFT")

    def test_mirrored_opinion_cannot_replace_a_broken_automatic_receipt(self):
        self.start()
        self.record(0)
        d = self.home/wf.consult.info(self.job)["key"]
        self.assertTrue((d/"r1.reply").is_file())
        (self.job/"research-1/results.tsv").write_text("changed results")
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="revisit",issue=None,
                                       evidence=self.write("more.tsv",seq())), "AWAIT_PREVIOUS 1")
        self.assertEqual(worker.ledger.budget.read(d)[0]["state"], "SUMMARY_DRIFT")
        self.assertFalse((d/"r2.tsv").exists())

    def test_missing_original_stops_followup_even_with_an_intact_results_file(self):
        root = self.w/"refs"
        root.mkdir()
        ref = root/"manual.txt"
        ref.write_text("Bearing load deflection constraint support dimensions.\n")
        sources.register(self.home/"library.tsv",[(root,"R1",None)])
        self.start()
        self.record(0,1,2)
        self.assertIn("PASSAGE", {r["status"] for r in self.results})
        ref.unlink()
        d = self.home/wf.consult.info(self.job)["key"]
        self.assertIn("BLOCKED", worker.review(wf,self.job,1))
        self.assertEqual(worker.ledger.budget.read(d)[0]["state"], "NO_ORIGINAL")
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="revisit",issue=None,
                                       evidence=self.write("more.tsv",seq())), "AWAIT_PREVIOUS 1")
        self.assertEqual(worker.ledger.budget.read(d)[0]["state"], "NO_ORIGINAL")
        self.assertFalse((d/"r2.tsv").exists())
        ref.write_text("Bearing load deflection constraint support dimensions.\n")
        self.assertIn("PASSAGE", worker.review(wf,self.job,1))
        current = worker.ledger.budget.read(d)[0]
        self.assertEqual(current["state"], "ANSWERED")
        self.assertIn("NO_ORIGINAL>ANSWERED", current["history"])

    def test_invalid_index_is_local_failure_only(self):
        (self.home/"library.tsv").write_bytes(b"invalid\x00bytes")
        self.start()
        self.record(0)
        self.assertEqual(self.results[0]["status"],"BLOCKED")
        self.assertEqual(self.results[-1]["status"],"OPINION")
        self.public.assert_called_once(); self.model.assert_called_once()

    def test_html_in_pdf_file_is_not_an_engineering_source(self):
        wrong=self.write("download.PDF",b"<!DOCTYPE html><html>not found</html>")
        real=self.write("guide.pdf",b"%PDF-1.5\n")
        batches=[]
        for i,parent in enumerate((wrong,real)):
            docs=self.w/str(i)
            docs.mkdir()
            (docs/"text.txt").write_text("Bearing load deflection constraint support dimensions. "+str(i))
            batches.append((docs,"printed",parent))
        sources.register(self.home/"library.tsv",batches)
        self.start("Review the bearing.")
        self.record(0)
        self.assertTrue(any(r["status"]=="BLOCKED" and r["note"]=="HTML_INSTEAD_OF_PDF"
                            for r in self.results))
        self.assertEqual([r["origin"] for r in self.results if r["status"]=="PASSAGE"],
                         [str((batches[1][0]/"text.txt").resolve())])
        self.record(1,2)
        self.assertIn("PASSAGE_PENDING_DECISION",worker.review(wf,self.job,1))
        real.write_bytes(b"<!doctype html><body>not a source</body>")
        self.assertIn("BLOCKED_UNSUPPORTED_ORIGINAL",worker.review(wf,self.job,1))
        real.write_bytes(b"%PDF-1.5\nchanged")
        self.assertIn("BLOCKED_ORIGINAL_DRIFT",worker.review(wf,self.job,1))
        self.public.assert_called_once(); self.model.assert_called_once()

    def test_missing_adapter_does_not_stop_internal_safety(self):
        (self.repo/"framework/tools/research_providers.py").unlink()
        self.start("制定工序，安排机加工。",[self.write("motion.tsv",path_data())],reviewed=True)
        self.record(0,1,2)
        wf.advance(self.job,True,None)
        self.assertIn("RESEARCH_BLOCKED",self.log.getvalue())
        self.assertIn("GEOMETRIC_CONFLICT",(self.job/"process.tsv").read_text())
        self.assertFalse((self.job/"research-1").exists())
        self.model.assert_not_called();self.public.assert_not_called()

    def test_ordinary_followup_checks_input_before_spending_round(self):
        self.start()
        self.record(0)
        d=self.home/worker.ledger.info(self.job)["key"]
        before=set(d.iterdir())
        def send(data,expected):
            path=self.write("more.tsv",data)
            err=StringIO()
            with patch.object(sys,"argv",["wf","more",str(self.job),"--evidence",str(path),
                                          "--why","New observations affect verification"]), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(wf.main(),expected,err.getvalue())
            return err.getvalue()
        for body,reason in [(b"item\tstatus\nprobe\tUNKNOWN\n","UNSTRUCTURED"),
                            (b"step\tx\n1\t1\n3\t4\n","OBSERVATION_GAP"),
                            (seq(9),"SHORT_OBSERVATION"),
                            (b"step\tx\n1\tPRIVATE_90437\n","ValueError")]:
            out=send(body,2)
            self.assertIn("LOCAL_REVIEW_ONLY "+reason+" NO_NEW_ROUND",out)
            self.assertNotIn("PRIVATE_90437",out)
            self.assertEqual(set(d.iterdir()),before)
            self.assertFalse((self.job/"question-2.md").exists())
        send(seq(),0)
        self.assertTrue((d/"r2.returned").exists())
        self.assertEqual((self.job/"research-2/observations-0.tsv").read_bytes(),seq())
        self.public.assert_called_once()
        self.model.assert_called_once()

    def test_fresh_trace_no_repeated_provider_then_issue_then_cap(self):
        self.start()
        self.record(0)
        evidence=self.write("observation.tsv",seq())
        def ask(key=None,path=None):
            return worker.operate(self.repo,self.job,1,"more",why="new information",issue=key,evidence=path)
        self.assertEqual(ask(path=evidence),"REQUESTED 2")
        self.assertIn("PROFILE",worker.perform(wf,self.job,2,new=seq()))
        self.assertEqual(ask(path=evidence),"REUSE 2")
        self.model.assert_called_once();self.public.assert_called_once()
        self.assertEqual(ask("Seat"),"REQUESTED 3")
        self.assertIn("OPINION",worker.perform(wf,self.job,3))
        self.assertEqual(ask("Catch"),"ROUND_LIMIT 3")
        self.assertEqual((self.public.call_count,self.model.call_count),(2,2))
        self.assertTrue(all(r["node"]=="Seat" for r in worker.table(self.job/"research-3/results.tsv")))
        self.assertFalse((self.job/"research-4").exists())

    def test_issue_tracks_its_sealed_motion_question_not_parent_tooling(self):
        self.start("另核对制造工艺、刀具、装夹、材料和进退路径。",reviewed=True)
        for name in wf.DRAFTS[0]:
            target=self.case/name
            shutil.copyfile(DEMO/"records"/name,target)
            if name=="tasks.tsv":
                target.write_text(target.read_text().replace(
                    "查两座反力符号和座体约束","核传动导程与转角、位移及反驱，私有代号XW8799"))
        wf.advance(self.job,False,"off")
        reply=worker.operate(self.repo,self.job,1,"more",why="刀具夹具 material XW8799",issue="Seat",evidence=None)
        self.assertEqual(reply,"REQUESTED 2")
        self.assertIn("OPINION",worker.perform(wf,self.job,2))
        topics=(self.job/"research-2/topics.txt").read_text().split()
        self.assertEqual(topics[0],"screw_motion")
        self.assertFalse({"cutting","manufacture","material"} & set(topics))
        self.assertEqual(self.public.call_args.args[0],topics)
        self.assertEqual(self.model.call_args.args[0],topics)
        prompt=(self.job/"research-2/method.txt").read_text()
        self.assertIn("反驱",prompt)
        self.assertNotIn("XW8799",prompt+provider.select(topics)[1])

    def test_screw_scope_bilingual_and_two_unrelated_controls(self):
        refs=[({"sha256":str(i)},s) for i,s in enumerate([
            "软管原材料，比较传动力矩、位移及输出位移。",
            "Power screw lead angle and self locking torque."])]
        query=[("A","比较传动导程与转角、位移、力矩及反驱。")]
        tags=scope.topics("",query)
        self.assertEqual([r[2]["sha256"] for r in scope.find(query,refs,topics=tags)],["1"])
        for q in ("加工螺纹，核对刀具及导程","螺栓拧紧扭矩与夹紧力","Please check the lead time."):
            self.assertNotIn("screw_motion",scope.topics("",[("A",q)]))
        self.assertEqual(scope.topics("",[("A","check screw mate travel")])[0],"screw_motion")

    def test_issue_keeps_parent_channel_controls(self):
        self.start("本次不要联网查询。另查切削。",reviewed=True)
        self.record(0)
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="check support",issue="Seat",evidence=None),
                         "REQUESTED 2")
        worker.perform(wf,self.job,2)
        self.assertEqual(self.model.call_count,2)
        self.public.assert_not_called()
        rows=worker.table(self.job/"research-2/results.tsv")
        self.assertEqual({r["method"] for r in rows if r["status"]=="USER_DISABLED"},{"public"})

    def test_incomplete_reply_cannot_unlock_new_round(self):
        self.start()
        f=self.write("manual","Actual manually submitted second opinion".encode())
        self.assertEqual(worker.operate(self.repo,self.job,1,"reply",author="test",opinion=f),"OPINION_RECORDED")
        (self.job/"opinion-1.md").write_text("changed")
        new=worker.operate(self.repo,self.job,1,"more",why="data changed",issue=None,evidence=self.write("t.tsv",seq()))
        self.assertEqual(new,"AWAIT_PREVIOUS 1")

    def two_rounds(self, early_reply):
        self.start()
        if early_reply:
            note=self.write("advice.md",b"Consider the support direction.")
            with patch.object(sys,"argv",["wf","reply",str(self.job),str(note),"--round","1","--author","reader"]):
                self.assertEqual(wf.main(),0)
        self.record(0)
        if early_reply:
            self.assertIn("ALREADY_ATTEMPTED",self.log.getvalue())
            self.assertFalse((self.job/"research-1").exists())
        with patch.object(sys,"argv",["wf","more",str(self.job),"--issue","Seat","--why","New observation"]):
            self.assertEqual(wf.main(),0)
        self.record(1,2)
        return self.home/wf.consult.info(self.job)["key"]

    def joined(self):
        start=self.log.tell()
        self.assertEqual(wf.advance(self.job,True,None),0)
        log=self.log.getvalue()[start:]
        self.assertIn("Product HOLD",log)
        self.assertIn("RESEARCH_TRACE 2",log)
        self.assertIn("/Seat=OPINION_PENDING_DECISION",log)
        return log

    def test_early_reply_is_only_an_opinion_and_does_not_hide_next_round(self):
        directory=self.two_rounds(True)
        before={p.name:p.read_bytes() for p in directory.iterdir()}
        log=self.joined()
        self.assertIn("CONSULT REQUESTED OPINIONS 2 REQUIRES_ADJUDICATION",log)
        self.assertIn("CONSULT_ROUND 1 OPINION_ONLY NO_AUTO_RESEARCH REQUIRES_ADJUDICATION NO_TRANSFER",log)
        self.assertNotIn("RESEARCH_TRACE 1",log)
        self.assertNotIn("RESEARCH_BLOCKED",log)
        old=self.job
        self.start(name="same")
        self.assertEqual(wf.consult.info(self.job)["state"],"REUSE")
        self.record(0)
        self.assertIn("CONSULT_RECHECK OPINION_ONLY NO_AUTO_RESEARCH REQUIRES_ADJUDICATION",self.log.getvalue())
        self.assertEqual({p.name:p.read_bytes() for p in directory.iterdir()},before)
        self.job=old
        (directory/"r1.attempt").write_text("failed automatic attempt")
        self.assertIn("RESEARCH_BLOCKED 1 ValueError OPINION_RESEARCH_CONFLICT",self.joined())
        (directory/"r1.attempt").unlink()
        (old/"opinion-1.md").write_text("changed")
        log=self.joined()
        self.assertIn("CONSULT_UNVERIFIED changed opinion 1",log)
        self.assertIn("RESEARCH_BLOCKED 1 ValueError OPINION_DRIFT",log)
        (directory/"r1.reply").write_text(worker.stamp(old/"opinion-1.md"))
        self.assertIn("RESEARCH_BLOCKED 1 ValueError OPINION_BINDING_DRIFT",self.joined())
        self.public.assert_called_once()
        self.model.assert_called_once()

    def test_lost_automatic_receipt_cannot_be_downgraded_to_a_reply(self):
        directory=self.two_rounds(False)
        (self.job/"research-1/results.tsv").write_text("damaged")
        self.assertIn("RESEARCH_BLOCKED 1 ValueError RESULT_DRIFT",self.joined())
        (directory/"r1.research").unlink()
        for erase in (False,True):
            if erase:
                shutil.rmtree(self.job/"research-1")
                for path in directory.glob("r1.*"):
                    if path.suffix not in (".reply",".tsv"):
                        path.unlink()
                for path in self.job.glob("lookup-1-*"):
                    path.unlink()
            log=self.joined()
            self.assertIn("RESEARCH_BLOCKED 1 ValueError MISSING_RECEIPT",log)
            self.assertNotIn("OPINION_ONLY",log)
        self.assertEqual((self.public.call_count,self.model.call_count),(2,2))

    def test_negative_control_no_task(self):
        self.fixture.write_text("把工艺表译成俄文并排序，原样保留图号。")
        wf.intake(self.job,self.fixture,[],None,"editing","")
        self.assertIn("SKIP",(self.job/"route.tsv").read_text())
        self.assertFalse((self.job/"consult.tsv").exists())
        self.public.assert_not_called(); self.model.assert_not_called()

    def test_recalled_method_requires_distinct_cases_rechecks_pins_and_groups(self):
        self.start()
        self.record(0,1,2)
        wf.advance(self.job,True,None)
        source=self.job/"lessons.tsv"
        method={k:"reviewed" for k in ("problem","cause","uncertainty","trigger","principle","counterexample",
                                      "limit","reopen","reviewer")}
        method.update(scope="LOCAL_RESEARCH_ONLY",method=lessons.PROFILE,
                      candidate=worker.table(source)[0]["fingerprint"])
        controls=[]
        for role,product,expected in [("prior","sleeve","GEOMETRIC_CONFLICT"),
                                      ("transfer","spindle","POSSIBLE_INTERFERENCE"),
                                      ("negative","editing","SKIP")]:
            order="请制定加工工序。" if role!="negative" else "翻译工艺卡。"
            raw=path_data().replace(b"solid",b"bound") if role=="transfer" else path_data()
            controls.append(dict(kind=role,product=product,expected=expected,
                    order=self.write(role+".md",order.encode()),segments=self.write(role+".tsv",raw)))
        with self.assertRaisesRegex(ValueError,"MISSING_CONTROLS"):
            lessons.register(self.repo,method,controls[:2],source,[])
        with self.assertRaisesRegex(ValueError,"RULE_ESCALATION"):
            lessons.register(self.repo,dict(method,scope="MANDATORY"),controls,source,[])
        signature=lessons.register(self.repo,method,controls,source,[])
        self.assertEqual(signature,lessons.register(self.repo,method,controls,source,[]))
        order=self.write("new.md","试制导套，安排机加工。".encode())
        dest=self.w/"later"
        wf.intake(dest,order,[self.write("stroke.tsv",path_data())],None,"independent-example","",**self.reviewed_fixture())
        self.assertFalse((dest/"method-checks.tsv").exists())
        wf.process_review(dest,False)
        check,=worker.table(dest/"method-checks.tsv")
        self.assertEqual(check["method_revision"],signature)
        self.assertEqual(check["path_test"],"OTHER_MEMBER_CONFLICT")
        self.assertEqual(check["check_member"],"collet")
        wf.process_review(dest,True)
        self.assertNotIn("DRIFT",self.log.getvalue())
        controls[1]["segments"].write_bytes(b"new data")
        wf.process_review(dest,True)
        self.assertIn("BLOCKED_SOURCE_CHANGED",self.log.getvalue())
        self.assertIn("NO_TRANSFER",self.log.getvalue())


    def test_public_miss_requires_same_ticket_and_decoded_original(self):
        page = b"<p>Green violet lavender apricot.</p>"
        self.public.side_effect = lambda tags: (*provider.select(tags), page)
        self.start("流体残差和流量是否满足设计要求？")
        self.record(0)
        row, = [r for r in self.results if r["method"] == "public"]
        self.assertEqual(row["status"], "NO_MATCH")
        out = self.job / "research-1"
        directory = self.home / wf.consult.info(self.job)["key"]
        worker.check_item(row, out, set(), directory=directory, i=1)
        with self.assertRaisesRegex(ValueError, "MISSING_RECEIPT"):
            worker.check_item(row, out, set(), directory=directory, i=2)
        (out / "public.raw").write_bytes(page + b"changed")
        with self.assertRaisesRegex(ValueError, "SOURCE_DRIFT"):
            worker.check_item(row, out, set(), directory=directory, i=1)
        self.assertEqual(worker.ledger.previous_return(directory, 1)[1], "SUMMARY_DRIFT")
        self.public.assert_called_once()

    def test_unbooked_snapshot_miss_is_not_a_new_search(self):
        page = b"<p>Green violet lavender apricot.</p>"
        local = self.write("notes.html", page)
        originals.register(self.home, provider.ITERATION, local, sources.sha(page), "approved-v1")
        self.start("流体残差和流量是否满足设计要求？")
        self.record(0)
        self.assertIn("CACHE_ONLY_MISS", [r["status"] for r in self.results])
        self.assertFalse(list(self.job.glob("lookup-*.txt")))
        self.assertNotEqual(worker.ledger.previous_return(self.home / wf.consult.info(self.job)["key"], 1)[1], "SEARCHED_NO_NEW")
        self.public.assert_not_called()

    def test_sourced_text_reused_without_repeat_web_query(self):
        page=b"<p>Iterative convergence pressure flow turbulence residual deflection load bearing</p>"
        local=self.write("notes.html",page)
        originals.register(self.home,provider.ITERATION,local,sources.sha(page),"approved-v1")
        self.start("流体残差和流量是否满足设计要求？")
        self.record(0)
        self.assertIn("original",[r["method"] for r in self.results])
        self.assertEqual((self.job/"research-1/public.raw").read_bytes(),page)
        self.public.assert_not_called()
        self.model.assert_called_once()
        self.assertFalse(list(self.job.glob("lookup-*.txt")))
        local.write_bytes(page+b"wrong")
        with self.assertRaisesRegex(ValueError,"ORIGINAL_DRIFT"):
            originals.retrieve(self.home,provider.ITERATION)
        other=self.write("changed.html",page+b" revised")
        originals.register(self.home,provider.ITERATION,other,sources.sha(other.read_bytes()),"approved-v2")
        with self.assertRaisesRegex(ValueError,"VERSION_CONFLICT"):
            originals.retrieve(self.home,provider.ITERATION)

    def test_trigger_tool_selection_readback_and_bounded_software_claim(self):
        self.start("安排工装与镗削工序，暂不进行试制。",reviewed=True)
        plan=worker.table(self.job/"selection.tsv")
        self.assertEqual([p["item"] for p in plan if p["item"] in planning.TIERS],list(planning.TIERS))
        self.assertTrue(any(p["item"]=="source" for p in plan))
        self.record(0)
        v=self.job/"verification"; v.mkdir()
        raw=b"trial\tdepth\nhit\t1.4\nclear\t0\nmiss\t0\n"
        (v/"log.tsv").write_bytes(raw)
        def case(name,tier,hit="hit",clear="clear",scope="holder",access="available"):
            return (name,"r2",tier,"boring","spindle",scope,access,"log.tsv",sources.sha(raw),"trial","depth",hit,clear)
        entries=[case("x","open","miss"),case("y","maker"),case("z","commercial"),
                 case("u","open",scope="face"),case("v","commercial",access="unverified"),
                 case("w","open",hit="hit",clear="hit")]
        (v/"probes.tsv").write_text(lessons.render(planning.MAP,entries))
        self.record(1,2)
        result={r["software"]:r for r in worker.table(self.job/"capabilities.tsv")}
        self.assertEqual(result["x"]["observed"],"MISSED_INTERFERENCE")
        self.assertEqual(result["y"]["priority"],"FIRST_REVIEW")
        self.assertEqual(result["z"]["priority"],"ALTERNATIVE")
        self.assertEqual(result["u"]["priority"],"FIRST_REVIEW")
        self.assertEqual(result["v"]["observed"],"UNVERIFIED_ACCESS")
        self.assertTrue(result["w"]["observed"].startswith("BLOCKED_"))
        self.assertTrue(all(r["transfer"]=="NO_TRANSFER" for r in result.values()))
        (v/"log.tsv").write_bytes(raw+b"new\t0\n")
        wf.advance(self.job,True,None)
        self.assertIn("PROBE_DRIFT",self.log.getvalue())

    def test_exclusion_is_not_a_manufacturing_request(self):
        flow="复核局部误差。只沿用已存流场。禁止重划、变更产品、生产试制、付费。"
        self.assertFalse(wf.manufacturing(flow))
        self.assertFalse(wf.manufacturing("核对流阻，不开展试制或生产。"))
        self.assertTrue(wf.manufacturing(flow+"但请规划加工工序。"))
        self.assertTrue(wf.manufacturing("未授权生产，但请核查夹持和镗削工序。"))
        self.assertNotIn("source\t",planning.plan("评估铸造工艺。",[]))
        self.assertTrue(wf.user_stops("本轮请把自动咨询关掉。"))
        self.assertTrue(wf.user_stops("Please disable second opinion.","model"))

    def test_machining_editorial_and_mixed_instructions(self):
        for text in ("翻译机加工检查表，保持数据。","把机加工检查表译成俄文，原样保留所有数值",
                     "把原材料表译成俄文，原样保留所有数值","整理轴承型号，按原表排序"):
            self.assertFalse(wf.manufacturing(text))
            self.assertEqual(wf.route(text)[0],"SKIP")
        for text in ("翻译机加工检查表，另请制定加工工序","翻译文件并核查刀柄夹持",
                     "禁止生产、核查镗削工序"):
            self.assertTrue(wf.manufacturing(text))
            self.assertEqual(wf.route(text)[0],"RESEARCH")
        self.assertEqual(wf.route("改掉标题错别字，取消回位弹簧")[0],"RESEARCH")

    def test_cross_tool_pair_is_not_a_control(self):
        raw=b"case\ttoolType\tdepth\nh\tA\t4\nc\tA\t0\nh2\tB\t0\nc2\tB\t0\n"
        p=self.write("scoped.tsv",raw)
        args=("test","v2","open","cut","holder","A","available",p.name,sources.sha(raw),"case","depth","h","c")
        row=dict(zip(planning.MAP,args))
        self.assertEqual(planning.probe(p.parent,row),"DISTINGUISHED_CONTROLS_ONLY")
        for alternative in (dict(clear="c2"),dict(scope="B"),dict(hit="h2")):
            with self.assertRaisesRegex(ValueError,"SCOPE_MISMATCH"):
                planning.probe(p.parent,row|alternative)
        self.assertEqual(planning.probe(p.parent,row|dict(scope="B",hit="h2",clear="c2")),
                         "MISSED_INTERFERENCE")

    def test_same_capability_must_keep_all_known_counterexamples(self):
        v=self.write("anchor.txt",b"").parent
        v=v/"verification"; v.mkdir()
        raw=b"case\ttoolType\tdepth\nh\tA\t4\nc\tA\t0\nthin\tA\t4\n"
        (v/"ctrl.tsv").write_bytes(raw)
        def item(name,tier,clear):
            return (name,"v1",tier,"cut","holder","A","available","ctrl.tsv",sources.sha(raw),"case","depth","h",clear)
        items=[item("x","open","c"),item("x","open","thin"),item("y","maker","c")]
        (v/"probes.tsv").write_text(lessons.render(planning.MAP,items))
        report=planning.evaluate(v.parent)
        self.assertIn("WITHHELD_OTHER_CONTROL",report)
        self.assertIn("FALSE_ALARM",report)
        self.assertEqual(report.count("FIRST_REVIEW"),1)
        self.assertIn("maker\th\tc\tDISTINGUISHED_CONTROLS_ONLY\tFIRST_REVIEW",report)

class Methods(unittest.TestCase):
    def test_shared_words_must_not_override_the_question(self):
        numeric=[("thermal","研究传热方程求解的初残差、压力和迭代次数")]
        mixed=numeric+[("seal","更换密封材料后核对热膨胀与尺寸公差")]
        tags=scope.topics("固定松弛系数。观察压力收敛和流量。",numeric)
        self.assertNotIn("relaxation",tags)
        self.assertEqual(provider.select(tags),("TEXT",provider.ITERATION))
        self.assertIn("geometry",scope.topics("",mixed))
        docs=[]
        for name,text in [("order.txt","pressure tolerance material seal thermal expansion dimensions"),
                          ("title.txt","residual pressure tolerance thermal . . . . . . . . 3-1"),
                          ("design.h","// residual pressure tolerance\nvoid continuityErrors();\nscalar relTol;\nSolverPerformance<Type> solve();"),
                          ("case.C", 'error << "initialResidual and pressure tolerance";'),
                          ("equation.C","r = sr.initialResidual(); // pressure at iteration"),
                          ("general.txt","residual stress and thermal expansion, pressure tolerance")]:
            docs.append((dict(source=name,sha256=sources.sha(text.encode())),text))
        hits=scope.find(numeric,docs,topics=tags)
        self.assertEqual([v[2]["source"] for v in hits],["equation.C"])
        hits=scope.find(mixed,docs)
        self.assertTrue(any(v[1]=="seal" and v[2]["source"]=="order.txt" for v in hits))
        self.assertFalse(any(v[1]=="thermal" and v[2]["source"]!="equation.C" for v in hits))
        self.assertEqual(scope.find(numeric,docs[:4]),[])

    def test_safety_in_source_selection(self):
        inputs=["unknown-private-id","https://example.com/private","cutting","access","manufacture"]
        kind,url=provider.select(inputs)
        self.assertEqual(kind,"LEAD")
        for token in inputs[:2]:
            self.assertNotIn(token,url)
            self.assertNotIn(token,provider.method_question(inputs))
        self.assertEqual(provider.select(["pressure","relaxation"]),("TEXT",provider.NOTES))
        self.assertEqual(provider.select(["flow","convergence"]),("TEXT",provider.ITERATION))
        self.assertIsNone(provider.select(inputs[:2]))
        self.assertEqual(provider.decode("LEAD",b'{"message":{"items":[]}}'),[])
        with self.assertRaisesRegex(ValueError,"INVALID_METADATA_RECORD"):
            provider.decode("LEAD",b'{"message":{"items":[null]}}')
        docs=[({"source":"one"},"Sealing pressure release with ease of machining. Dimensional tolerance."),
              ({"source":"two"},"Boring bar overhang and fixture clamping, radial load and deflection.")]
        for row,body in docs:
            row["sha256"]=sources.sha(body.encode())
        results=sources.find_passages([("Tool","核对镗刀装夹与载荷、尺寸")],docs,topics=inputs)
        self.assertEqual([r[2]["source"] for r in results],["two"])

    def test_no_api_provider_or_login_fallback(self):
        with patch.object(provider.shutil,"which",return_value="/usr/bin/codex"),\
             patch.dict(os.environ,{"OPENAI_API_KEY":"not-usable","MODEL":"private"}),\
             patch.object(provider.subprocess,"run",return_value=Mock(returncode=0,
                          stdout="Logged in using an API key",stderr="")) as run:
            with self.assertRaisesRegex(ValueError,"CHATGPT_SIGNIN_UNAVAILABLE"):
                provider.codex_opinion(["flow"])
            run.assert_called_once()
            self.assertNotIn("OPENAI_API_KEY",run.call_args.kwargs["env"])
            self.assertNotIn("MODEL",run.call_args.kwargs["env"])

    def test_channel_matching_does_not_follow_incidental_text(self):
        for s in ("不得关闭咨询","自动咨询目前默认用codex内部的就行。","问一下关闭咨询能不能用？","咨询记录写为 off"):
            self.assertFalse(wf.user_stops(s))
        for s in ("请关闭额外咨询。","本轮停用咨询","禁用自动咨询","No consultation"):
            self.assertTrue(wf.user_stops(s))
        self.assertTrue(wf.user_stops("本次关闭外部公开资料搜索。","public"))
        self.assertFalse(wf.user_stops("本次关闭外部公开资料搜索。","model"))

    def test_conditional_semantics_and_input_integrity(self):
        data=path_data()
        def run(x):
            return [row[-3] for row in process.screen([(Path("m.tsv"),x)])]
        self.assertEqual(run(data),["GEOMETRIC_CONFLICT","CLEAR_SECTION_ONLY"])
        self.assertEqual(run(data.replace(b"solid",b"bound"))[0],"POSSIBLE_INTERFERENCE")
        self.assertEqual(run(data.replace(b"-50\t30",b"-50\t12"))[0],"TOUCH_OR_END_REVIEW")
        self.assertEqual(run(data.replace(b"-50\t30",b"-50\t11"))[0],"DISJOINT")
        for bad in (data.replace(b"\t7\t1",b"\tnan\t1"),data.replace(b"\tR0\t",b"\tR1\t",1),
                    data.split(b"\n",1)[0]+b"\n"):
            with self.assertRaises(ValueError):
                run(bad)
        self.assertFalse(process.applicable("翻译工序表并排序。"))
        self.assertTrue(process.applicable("改掉标题错字，另请安排试制。"))
        self.assertTrue(process.applicable("规划以下车间工作。",[Path("r1.step")]))

    def test_series_and_cross_version_separation(self):
        supplied=[(Path("t.tsv"),seq())]
        self.assertTrue(windows.applicable("复核是否稳定。",supplied))
        self.assertFalse(windows.applicable("翻译稳定性报告。",supplied))
        self.assertFalse(windows.applicable("评估机械稳定性。",[(Path("x"),b"dim\tcentre\n")]))
        flat=seq().replace(b"\t12\n",b"\t4\n")
        self.assertEqual(windows.compare(supplied)[0][-2],"FLAT_TAIL_WITH_CHANGE")
        profile=sources.observations(seq())
        issues=[("Fixture","刀杆切削刚度装夹与进给的比较"),("Thermal","测量温度与工件热胀")]
        self.assertEqual(worker.observation_node(profile,issues),"Thermal")
        self.assertEqual(worker.observation_node(profile,issues+[("Other","外部温度")]),"-")
        self.assertEqual(worker.observation_node(profile,issues[:1]),"-")
        both=seq()+flat.split(b"\n",1)[1].replace(b"R1",b"R2")
        self.assertEqual(len(sources.observations(both)),3)
        for bad in [seq(9),seq(0),seq().replace(b"\t12\n",b"\tNaN\n"),
                    seq().replace(b"\t2\t",b"\t3\t"),seq().replace(b"temp_C",b"iteration")]:
            with self.assertRaises(ValueError):
                sources.observations(bad)

    def test_original_parent_drift(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            source=folder/"parent.pdf";source.write_bytes(b"original")
            articles=folder/"pages"; articles.mkdir()
            (articles/"p.txt").write_text("load pressure sensor")
            index=folder/"catalog.tsv"
            sources.register(index,[(articles,"R0",source)])
            source.write_bytes(b"missing content")
            with self.assertRaisesRegex(ValueError,"ORIGINAL_DRIFT"):
                list(sources.documents(index))

    def test_readiness_can_be_discovered_from_sealed_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            case=folder/"case"
            case.mkdir()
            (folder/"request.md").write_text("请根据预热记录判断能否精加工。")
            first=case/"first.tsv"
            first.write_text("id\tclaim\nItem\t比较温度是否平稳。\n")
            pin=case/"first.sha256"
            pin.write_text(f"{lessons.digest(first.read_bytes())}  first.tsv\n")
            (folder/"first.pin").write_text(lessons.digest(pin.read_bytes()))
            with patch.object(lessons,"apply_checked",return_value="CHECK") as run:
                self.assertEqual(lessons.series(ROOT,folder,[(Path("a"),seq())],write=True),"CHECK")
                run.assert_called_once()
                first.write_text("id\tclaim\nItem\t不变。\n")
                with self.assertRaisesRegex(ValueError,"INITIAL_EVIDENCE_DRIFT"):
                    lessons.series(ROOT,folder,[(Path("a"),seq())],write=True)


class ConsultLedger(unittest.TestCase):
    """The quota ledger of one decision.

    Only new checks are added here: the same version and the same decision
    must not open a second round, a closed channel must be named, a round that
    has not come back must be named, and the third round must be the last.
    """

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w=Path(tmp.name)
        self.repo=self.w/"repo"
        self.job=self.w/"job"
        self.fixture=self.w/"order.md"
        self.fixture.write_text((DEMO/"change.md").read_text())
        env=patch.dict(os.environ,WF_CONSULT="off",WF_PUBLIC_LOOKUP="off",WF_RESEARCH_LIBRARY="/not-the-library")
        env.start();self.addCleanup(env.stop)
        for name in ("GIT_DIR","GIT_WORK_TREE","GIT_COMMON_DIR"):
            os.environ.pop(name,None)
        for f in (*wf.CORE,*wf.EXTRA,*wf.WORKER,"framework/tools/manufacturing_review.py",
                  "framework/tools/engineering_lessons.py","framework/tools/window_review.py",
                  "framework/tools/process_planning.py"):
            (self.repo/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/f,self.repo/f)
        subprocess.run(["git","init","-q",self.repo],check=True)
        self.home=self.repo/".git/wf001-consult"
        self.home.mkdir()
        self.log=StringIO()
        raw=json.dumps({"message":{"items":[{"DOI":"10.1234/sample","title":["Preload and bearings"]}]}}).encode()
        self.public=Mock(side_effect=lambda tags: (*provider.select(tags),raw))
        self.model=Mock(side_effect=lambda tags: (provider.method_question(tags),"Codex test double","Consider another boundary."))
        for hook in (patch.object(wf,"ROOT",self.repo),patch.object(provider,"retrieve",self.public),
                     patch.object(provider,"codex_opinion",self.model),
                     patch.object(provider,"build_opener",side_effect=AssertionError),
                     contextlib.redirect_stdout(self.log)):
            hook.__enter__()
            self.addCleanup(hook.__exit__,None,None,None)

    def write(self,name,data):
        f=self.w/name
        f.write_bytes(data)
        return f

    def start(self,files=(),name="job",text=None):
        if text is not None:
            self.fixture.write_text(text+"\n"+(DEMO/"change.md").read_text())
        self.job=self.w/name
        self.case=self.job/"case"
        self.assertEqual(wf.intake(self.job,self.fixture,files,"auto","demo",""),0)
        self.assertTrue(self.case.is_dir())

    def record(self,*stages):
        for stage in stages:
            for f in wf.DRAFTS[stage]:
                shutil.copyfile(DEMO/"records"/f,self.case/f)
            wf.advance(self.job,False,"off")

    def ledger(self):
        """The quota ledger and the budget module of this decision."""
        budget=worker.ledger.budget
        key=wf.consult.info(self.job)["key"]
        return budget, self.home/key

    def states(self):
        budget,directory=self.ledger()
        return [row["state"] for row in budget.read(directory)]

    NEUTRAL_ORDER = ("请核对这个反例。原记录说甲，后来报告说乙。本件外形不变。"
                     "位置需要调整。方案甲先保留。方案乙也可行。最后需要取舍。")
    NEUTRAL_FIRST = ("id\tkind\tneeds\tanchor\tclaim\n"
                     "Datum\tbase\t-\t本件外形不变\t现物外形保持原样，只核对记录里的说法。\n"
                     "Bend\trisk\tDatum\t后来报告说乙\t后来说法不同，需要核对。\n"
                     "Seat\tlink\tBend\t原记录说甲\t原来说法要放在一起看。\n"
                     "Place\tcheck\tDatum\t位置需要调整\t先确认是否真的需要改动。\n"
                     "Brace\toption\tPlace\t方案甲先保留\t保留原来的做法作为备选。\n"
                     "Access\toption\tPlace\t方案乙也可行\t另一个备选做法。\n"
                     "Choice\tpick\tBrace,Access\t最后需要取舍\t两者之间需要作出选择。\n")
    NEUTRAL_TASKS = ("id\tpriority\tcondition\tobservation\texpected\topposite\tdecision\n"
                     "Bend\tP0\t日常情况\t观察实际报告\t说法一致\t说法不同\t需要核对\n"
                     "Seat\tP0\t日常情况\t观察实际记录\t记录一致\t记录不同\t需要并看\n"
                     "Place\tP0\t日常情况\t观察实际位置\t不用改动\t需要改动\t先确认是否需要改动\n")

    def start_neutral(self, tamper=False, *, body="unrelated neutral notice text", name="doc.txt"):
        """A sealed-question fixture whose text selects no public search topic."""
        self.fixture.write_text(self.NEUTRAL_ORDER)
        self.job = self.w / "neutral"
        self.case = self.job / "case"
        self.assertEqual(wf.intake(self.job, self.fixture, [], "auto", "neutral", ""), 0)
        (self.case / "first.tsv").write_text(self.NEUTRAL_FIRST)
        (self.case / "tasks.tsv").write_text(self.NEUTRAL_TASKS)
        local = self.w / "neutral-library"
        local.mkdir()
        (local / name).write_text(body)
        sources.register(self.home / "library.tsv", [(local, "R1", None)])
        if tamper:
            (local / "doc.txt").write_text("changed after registration")
        wf.advance(self.job, False, "off")

    def test_a_lookup_booking_is_not_a_search_receipt(self):
        self.start()
        budget, directory = self.ledger()
        self.assertEqual(budget.read(directory)[0]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(worker.operate(self.repo, self.job, 1, "lookup", query="neutral sample query"),
                         "LOOKUP_RESERVED 1/2")
        row = budget.read(directory)[0]
        self.assertEqual((row["state"], row["lookup_used"]), ("AWAITING_PREVIOUS", "1"))
        self.assertEqual(worker.ledger.previous_return(directory, 1)[1], "AWAITING_PREVIOUS")
        self.assertEqual(worker.operate(self.repo, self.job, 1, "lookup", query="neutral sample query"),
                         "REUSE_LOOKUP")
        row = budget.read(directory)[0]
        self.assertEqual((row["state"], row["lookup_used"]), ("AWAITING_PREVIOUS", "1"))
        self.assertEqual(worker.operate(self.repo, self.job, 1, "lookup", query="another query"),
                         "LOOKUP_RESERVED 2/2")
        self.assertEqual(worker.operate(self.repo, self.job, 1, "lookup", query="third query"),
                         "LOOKUP_LIMIT")
        row = budget.read(directory)[0]
        self.assertEqual((row["state"], row["lookup_used"]), ("QUOTA_EXHAUSTED", "2"))
        self.assertNotIn("NO_NEW_BASIS", row["history"])
        limits = budget.limits(self.repo, wf.consult.info(self.job)["key"])
        self.assertEqual((limits["rounds_used"], limits["lookups_left"]), (1, 0))
        self.assertFalse((directory / "r2.tsv").exists())

    def test_real_search_without_hit_is_searched_no_new_after_reservation(self):
        self.start_neutral()
        budget, directory = self.ledger()
        row = budget.read(directory)[0]
        self.assertEqual((row["state"], row["lookup_used"]), ("SEARCHED_NO_NEW", "1"))
        self.assertEqual(row["history"], "AWAITING_PREVIOUS>SEARCHED_NO_NEW")
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        self.public.assert_not_called()
        self.model.assert_not_called()
        # The real search consumed LOOKUP_RESERVED and recorded its query.
        ticket = directory / "r1.lookup1"
        query = (self.job / "lookup-1-1.txt").read_text().strip()
        self.assertTrue(ticket.is_file())
        self.assertEqual(ticket.read_text(), sources.sha(query.encode()))
        self.assertIn("R1-E1/local=NO_MATCH", self.log.getvalue())
        results = worker.table(self.job / "research-1/results.tsv")
        self.assertEqual([r["status"] for r in results],
                         ["NO_MATCH", "NO_SAFE_QUERY", "NO_SAFE_QUERY"])
        answered, state, _, _ = worker.ledger.previous_return(directory, 1)
        self.assertFalse(answered)
        self.assertEqual(state, "SEARCHED_NO_NEW")
        # Without a stated change no new round or lookup opens; the receipt stays.
        before = budget.read(directory)
        self.assertEqual(worker.operate(self.repo, self.job, 1, "more", why="", issue=None,
                                        evidence=None), "NO_NEW_BASIS_REQUEST")
        self.assertEqual(budget.read(directory), before)
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertEqual(budget.limits(self.repo, wf.consult.info(self.job)["key"])["rounds_used"], 1)
        # A stated change opens round 2 in the same decision without resetting the quota.
        evidence = self.write("observation.tsv", seq())
        self.assertEqual(worker.operate(self.repo, self.job, 1, "more", why="new observations",
                                        issue=None, evidence=evidence), "REQUESTED 2")
        self.assertTrue((directory / "r2.tsv").is_file())
        self.assertEqual(budget.read(directory)[0]["state"], "SEARCHED_NO_NEW")
        limits = budget.limits(self.repo, wf.consult.info(self.job)["key"])
        self.assertEqual((limits["rounds_used"], limits["rounds_left"]), (2, worker.ledger.CAP - 2))

    def test_only_table_header_cannot_certify_a_search(self):
        self.start_neutral(body="parameter\tvalue\tunit\n", name="ref.tsv")
        budget, directory = self.ledger()
        self.assertEqual(budget.read(directory)[0]["state"], "NO_ORIGINAL")
        self.assertEqual(worker.table(self.job/"research-1/results.tsv")[0]["status"], "BLOCKED")
        self.assertEqual(worker.ledger.previous_return(directory, 1)[1], "NO_ORIGINAL")

    def test_blank_source_is_not_a_search(self):
        self.start_neutral(body="  \t\n  ")
        self.assertNotIn("NO_MATCH", [row["status"] for row in worker.table(self.job/"research-1/results.tsv")])
        self.assertEqual(worker.ledger.previous_return(self.ledger()[1], 1)[1], "NO_ORIGINAL")

    def test_miss_rechecks_every_document_and_bound_ticket_without_rebooking(self):
        self.start_neutral()
        budget, directory = self.ledger()
        item = self.w / "neutral-library/doc.txt"
        ticket = directory / "r1.lookup1"
        query = self.job / "lookup-1-1.txt"
        original = {path: path.read_bytes() for path in (ticket, query, item)}
        before = budget.read(directory)
        def check(state):
            self.assertEqual(worker.ledger.previous_return(directory, 1)[1], state)
            self.assertEqual(budget.read(directory), before)
            self.assertFalse((directory / "r1.lookup2").exists())
        for path in original:
            path.unlink()
            check("NO_ORIGINAL")
            path.write_bytes(original[path])
        item.write_text("changed original")
        check("SUMMARY_DRIFT")
        item.write_bytes(original[item])
        query.write_text("another lookup\n")
        ticket.write_text(sources.sha(b"another lookup"))
        check("SUMMARY_DRIFT")
        ticket.unlink()
        query.unlink()
        check("NO_ORIGINAL")
        for path, data in original.items():
            path.write_bytes(data)
        check("SEARCHED_NO_NEW")
        self.public.assert_not_called()
        self.model.assert_not_called()

    def test_real_search_checks_original_before_filing_no_new(self):
        self.start_neutral(tamper=True)
        budget, directory = self.ledger()
        row = budget.read(directory)[0]
        self.assertEqual((row["state"], row["lookup_used"]), ("NO_ORIGINAL", "1"))
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        answered, state, _, _ = worker.ledger.previous_return(directory, 1)
        self.assertFalse(answered)
        self.assertEqual(state, "NO_ORIGINAL")
        results = worker.table(self.job / "research-1/results.tsv")
        self.assertEqual((results[0]["status"], results[0]["method"]), ("BLOCKED", "local"))

    def test_failure_channels_stay_named_without_retry(self):
        self.public.side_effect = TimeoutError("private text")
        self.model.side_effect = ValueError("CODEX_CHATGPT_SIGNIN_UNAVAILABLE")
        self.start()
        self.record(0)
        budget, directory = self.ledger()
        self.assertEqual(budget.read(directory)[0]["state"], "TOOL_UNAVAILABLE")
        self.assertEqual((self.public.call_count, self.model.call_count), (1, 1))
        evidence = self.write("observation.tsv", seq())
        self.assertEqual(worker.operate(self.repo, self.job, 1, "more", why="revisit",
                                        issue=None, evidence=evidence), "AWAIT_PREVIOUS 1")
        self.assertEqual(budget.read(directory)[0]["state"], "TOOL_UNAVAILABLE")
        self.assertEqual((self.public.call_count, self.model.call_count), (1, 1))
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        # User-closed channels are named USER_DISABLED and are not retried either.
        self.fixture.write_text("本次不要联网查询。请禁用次级模型咨询。\n" +
                                (DEMO / "change.md").read_text())
        self.job = self.w / "closed"
        self.case = self.job / "case"
        self.assertEqual(wf.intake(self.job, self.fixture, (), "auto", "demo-closed", ""), 0)
        for name in wf.DRAFTS[0]:
            shutil.copyfile(DEMO / "records" / name, self.case / name)
        wf.advance(self.job, False, "off")
        budget, directory = self.ledger()
        self.assertEqual(budget.read(directory)[0]["state"], "USER_DISABLED")
        self.assertEqual((self.public.call_count, self.model.call_count), (1, 1))
        self.assertEqual(worker.operate(self.repo, self.job, 1, "more", why="", issue=None,
                                        evidence=None), "NO_NEW_BASIS_REQUEST")
        self.assertEqual(budget.read(directory)[0]["state"], "USER_DISABLED")
        self.assertEqual((self.public.call_count, self.model.call_count), (1, 1))
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())

    def test_same_version_and_decision_do_not_open_a_second_round(self):
        self.start()
        self.record(0)
        budget,directory=self.ledger()
        before=budget.read(directory)
        self.assertEqual(len(before),1)
        self.start(name="same")
        self.assertEqual(wf.consult.info(self.job)["state"],"REUSE")
        self.record(0)
        self.assertEqual(budget.read(directory),before)
        key=wf.consult.info(self.job)["key"]
        self.assertEqual(budget.limits(self.repo,key)["rounds_used"],1)
        self.assertEqual(budget.limits(self.repo,key)["rounds_left"],worker.ledger.CAP-1)

    def test_a_closed_channel_is_named_in_the_ledger(self):
        self.start(text="请禁用次级模型咨询。")
        self.record(0)
        results=worker.table(self.job/"research-1/results.tsv")
        self.assertEqual([r["status"] for r in results].count("USER_DISABLED"),1)
        self.assertIn("USER_DISABLED",self.states())
        self.model.assert_not_called()
        self.record(1,2)
        wf.advance(self.job,True,None)
        self.assertIn("USER_DISABLED",self.states())
        self.start(name="same")
        self.record(0)
        self.assertIn("USER_DISABLED",self.states())

    def test_a_round_that_has_not_come_back_is_named(self):
        self.start()
        self.assertEqual(wf.consult.info(self.job)["state"],"REQUESTED")
        evidence=self.write("observation.tsv",seq())
        answer=worker.operate(self.repo,self.job,1,"more",why="new information",
                              issue=None,evidence=evidence)
        self.assertEqual(answer,"AWAIT_PREVIOUS 1")
        self.assertIn("AWAITING_PREVIOUS",self.states())
        self.assertFalse((self.job/"question-2.md").exists())

    def test_the_third_round_is_the_last(self):
        self.start()
        self.record(0)
        evidence=self.write("observation.tsv",seq())
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="new information",
                                        issue=None,evidence=evidence),"REQUESTED 2")
        self.assertIn("PROFILE",worker.perform(wf,self.job,2,new=seq()))
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="new information",
                                        issue="Seat",evidence=None),"REQUESTED 3")
        self.assertIn("OPINION",worker.perform(wf,self.job,3))
        self.assertEqual(worker.operate(self.repo,self.job,1,"more",why="new information",
                                        issue="Catch",evidence=None),"ROUND_LIMIT 3")
        budget,directory=self.ledger()
        key=wf.consult.info(self.job)["key"]
        self.assertEqual(budget.limits(self.repo,key)["rounds_used"],worker.ledger.CAP)
        self.assertEqual(budget.limits(self.repo,key)["rounds_left"],0)
        self.assertIn("QUOTA_EXHAUSTED",self.states())
        self.assertFalse((self.job/"research-4").exists())


if __name__=="__main__":
    unittest.main()
