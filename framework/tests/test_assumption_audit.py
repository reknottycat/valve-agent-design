"""Ordinary WF entry and public counterexamples only. No live solver or consultation."""
from contextlib import redirect_stdout
import csv
from datetime import datetime, timezone
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"framework/tools"))
import assumption_audit as aa
import engineering_workflow as wf
import research_actions as sr
import research_providers as provider
import review_board as board

DEMO=ROOT/"research/wf-001/entry"
WHEN="2026-02-05T10:00:00+08:00"
CUTOFF="2026-02-05T11:00:00+08:00"
USE="评估支座反力方向"
WITNESS="实际轴径、载荷方向、支承能力均未知"


class Conditions(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.job=self.home/"run"
        self.case=self.job/"case"
        self.out=StringIO()
        for ctx in (redirect_stdout(self.out),patch.dict(os.environ,{})):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__,None,None,None)
        for var in ("GIT_DIR","GIT_WORK_TREE","GIT_COMMON_DIR"):
            os.environ.pop(var,None)

    def copy(self,*names):
        for name in names:
            shutil.copyfile(DEMO/"records"/name,self.case/name)

    def setup_job(self, *, automatic=False, reader="SELF", view=True, extra=""):
        request=self.home/"request.md"
        if automatic:
            repo=self.home/"isolated"
            for part in [".agents","framework/tools","framework/review"]:
                shutil.copytree(ROOT/part,repo/part,ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run(["git","init","-q",repo],check=True)
            ctx=patch.object(wf,"ROOT",repo)
            ctx.__enter__()
            self.addCleanup(ctx.__exit__,None,None,None)
        request.write_text((DEMO/"change.md").read_text()+"\n请评估原方案能否沿用。"+extra+
                           ("关闭公开搜索。" if automatic else "关闭额外咨询。"))
        self.assertEqual(wf.intake(self.job,request,[],None,"public-only",""),0)
        source=self.job/"assumption-input"
        self.assertEqual({p.name for p in source.iterdir()},{"readme.md","original.md"})
        self.assertEqual((source/"original.md").read_bytes(),request.read_bytes())
        self.copy("first.tsv","tasks.tsv")
        (self.case/"trials.tsv").write_text(aa.TRIALS+"\nSeat\tAngle\tlocal\tready\tR17\tlive\tshaft\t"
            "force\treadback\tdown\tup\t反力会变化\t保留\t重算\n")
        self.item=dict(id="Axis",reader=reader,input=wf.digest(request.read_bytes()),origin="NECESSARY",
                       anchor="正常运行时带的合力按竖直向下 800 N 比较",purpose=USE,
                       premise="实际合力线须与简化方向相符",expected="down",counter="up",
                       effect="改变支座反力",minimum="同版张力与方向记录",joint="-")
        if view:
            self.write("conditions.tsv",aa.CONDITIONS,[self.item])

    def write(self,name,fields,rows):
        (self.case/name).write_text(aa.lines(fields,rows))

    def rebut(self,**kw):
        self.copy("challenge.tsv","later.md")
        r=dict(id="Axis",node="Seat",targets="-",issue="ER-A",finding="OPEN",
               anchor=WITNESS,event="-",asof=CUTOFF,probe="Angle")
        r.update(kw)
        self.write("assessment.tsv",aa.ASSESS,[r])
        return r

    def traces(self,**change):
        (self.job/"verification").mkdir(exist_ok=True)
        witness=self.job/"verification"/"reading.txt"
        witness.write_text(aa.READINGS.split("\tsource")[0]+"\nAngle\tR17\tlive\tshaft\tforce\treadback\tdown\n")
        pin=wf.digest(witness.read_bytes())
        event=dict(purpose=USE,software="engine-1",model="R17",parameters="loadcase-2",
                   batch="batch017",state="live",output=pin,override="NONE",reason="-")
        a=dict(event,id="Run01",phase="RUN",parent="-",at=WHEN)
        b=dict(event,id="Decision02",phase="DECISION",parent="Run01",at=CUTOFF)
        b.update(change)
        rows=[]
        for r in [a,b]:
            path=self.job/"verification"/(r["id"]+".tsv")
            path.write_text(aa.lines(aa.USAGE.split(" source")[0],[r]))
            rows.append(dict(r,source=path.name,sha256=wf.digest(path.read_bytes()),anchor=r["id"]))
        self.write("usage.tsv",aa.USAGE,rows)

    def observe(self, value):
        witness=self.job/"verification"/"reading.txt"
        tag="Angle"
        (self.case/"readings.tsv").write_text(aa.READINGS+"\nAngle\tR17\tlive\tshaft\tforce\treadback\t"+
              value+"\treading.txt\t"+wf.digest(witness.read_bytes())+"\t"+tag+"\n")
        later=self.case/"later.md"
        if tag not in later.read_text():
            with later.open("a") as f:
                f.write("\n"+tag+"\n")

    def result(self):
        raw,roots,status=aa.compare(self.case,"impact")
        return next(csv.DictReader(StringIO(raw),delimiter="\t")),roots,status

    def test_normal_intents_and_edit_controls(self):
        for order in ("用模型估算新方案能耗","这次仿真结果可以交付复审吗","前版结论能否沿用？",
                      "复核一项出厂判断的反例","更正拼写，同时预测新方案结果","按试算选型"):
            action,reason=wf.route(order)
            self.assertEqual(action,"RESEARCH",order)
            self.assertTrue(wf.consequence(order,reason))
        for order in ("请把仿真报告译成英文，保持数值原样","仅修改《模型选型》标题错字",
                      "整理轴承型号，按原表排序","把原材料表译成俄文，原样保留所有数值"):
            self.assertEqual(wf.route(order)[0],"SKIP",order)

    def test_existing_catalog_fields_do_not_consume_a_research_round(self):
        # Attachment titles describe projects, not instructions to carry them out.
        table=self.home/"catalog.tsv"
        table.write_text("编号\t名称\n1\t支承架热态估算\n2\t导向间隙计算\n")
        name="将估算单按编号由小到大排成三列表，名称与日期照录。"
        order=self.home/"list.md"
        order.write_text(name)
        self.assertEqual(wf.intake(self.job,order,[table],"auto","catalog",""),0)
        self.assertTrue((self.job/"route.tsv").read_text().splitlines()[1].startswith("SKIP\t"))
        for x in ("consult.tsv","assumption-scope.tsv","assumption-input","case"):
            self.assertFalse((self.job/x).exists())
        for more in ("还需判断能不能按这份估算交付","再核算偏载下的间隙","并分析过热原因"):
            action,reason=wf.route(name+more+"\n附件 1　"+table.read_text(),[table])
            self.assertEqual(action,"RESEARCH")
            self.assertTrue(wf.consequence(name+more,reason))
        self.assertNotEqual(wf.route("只列出泄漏的原因")[0],"SKIP")

    def test_unbound_trial_scope_remains_visible_after_exclusion(self):
        self.setup_job()
        self.traces(phase="TRIAL")
        self.assertFalse(list(aa.unverified_fields(aa.timeline(self.case))))
        source=self.job/"verification"/"brief.txt"
        source.write_text("旧台架试验于周一执行，未给定运动方向。")
        items=list(aa.rc.table(self.case/"usage.tsv",aa.USAGE).values())
        items[1].update(source=source.name,sha256=wf.digest(source.read_bytes()),
                        anchor="旧台架试验于周一执行",state="X positive")
        self.write("usage.tsv",aa.USAGE,items)
        events=aa.timeline(self.case)
        hints=list(aa.unverified_fields(events))
        self.assertEqual(len(hints),1)
        self.assertEqual(hints[0][:2],("Decision02","TRIAL"))
        self.assertIn("state",hints[0][2].split(","))
        self.assertEqual(aa.binding(events,"Decision02",USE,CUTOFF),"TRIAL_ONLY")
        items[1]["state"]="-"
        self.write("usage.tsv",aa.USAGE,items)
        self.assertNotIn("state",next(aa.unverified_fields(aa.timeline(self.case)))[2].split(","))

    def test_scope_coverage_independent_of_first(self):
        self.setup_job()
        # Two link nodes in both copies: the omission must not remove a required role.
        draft=self.case/"first.tsv"
        draft.write_text(draft.read_text().replace("Catch\tcheck\t","Catch\tlink\t"))
        self.rebut()
        normal,roots,status=self.result()
        self.assertEqual((normal["coverage"],roots,status),("DECLARED",{"Seat"},"SELF_REVIEW"))
        self.assertNotIn("Bend",normal["reopen"].split(","))
        self.assertIn("Choice",normal["reopen"].split(","))
        for name in ("first.tsv","tasks.tsv"):
            p=self.case/name
            keep=[r.replace(",Seat\t","\t") for r in p.read_text().splitlines() if not r.startswith("Seat\t")]
            p.write_text("\n".join(keep)+"\n")
        (self.case/"trials.tsv").unlink()
        self.rebut(node="-",targets="Access")
        missing,roots,_=self.result()
        self.assertEqual((missing["coverage"],roots),("OMITTED",{"Access"}))
        self.assertEqual(missing["reopen"],"Access,Choice")
        self.assertEqual(missing["boundary"],"NO_TRANSFER")

    def test_joint_condition_and_counter(self):
        self.setup_job()
        a=self.item
        b=dict(a,id="Lever",origin="EXPLICIT",anchor="轴承座、输入端和底板不动",premise="两端不动")
        c=dict(a,id="Both",origin="HYPOTHESIS",joint="Axis,Lever",premise="出现组合影响")
        self.write("conditions.tsv",aa.CONDITIONS,[a,b,c])
        self.assertEqual(len(aa.raw_view(self.case)),3)
        for bad in (dict(c,joint="Both,Lever"),dict(c,counter=c["expected"]),
                    dict(c,input="0"*64),dict(c,anchor="安装时用夹块保持定位")):
            self.write("conditions.tsv",aa.CONDITIONS,[a,b,bad])
            with self.assertRaises(ValueError):
                aa.raw_view(self.case)

    def test_publication_trial_execution_and_adoption(self):
        self.setup_job()
        self.traces()
        self.rebut(event="Decision02",finding="SUPPORTED")
        self.assertEqual(self.result()[0]["binding"],"MISSING_OBSERVATION")
        self.observe("down")
        row,roots,_=self.result()
        self.assertEqual((row["binding"],row["finding"],roots),("MATCHED_RECORDS","SUPPORTED",set()))
        self.assertEqual(row["boundary"],"NO_TRANSFER")
        self.observe("up")
        self.assertEqual(self.result()[0]["binding"],"OBSERVED_COUNTEREXAMPLE")
        self.assertEqual(self.result()[0]["finding"],"CONFLICT")
        self.observe("down")
        for stage in ("DOCUMENT","TRIAL","RUN"):
            self.traces(phase=stage)
            row,roots,_=self.result()
            self.assertEqual((row["binding"],row["finding"],roots),(stage+"_ONLY","EVIDENCE_GAP",{"Seat"}))
        for k in aa.SCOPE.split():
            self.traces(**{k:"other"})
            row,roots,_=self.result()
            self.assertEqual(row["binding"],"MISMATCH_"+k.upper())
            self.assertEqual(row["finding"],"CONFLICT")
            self.traces(**{k:"?"})
            self.assertEqual(self.result()[0]["binding"],"UNKNOWN_"+k.upper())

    def test_timestamp_override_and_source_recheck(self):
        self.setup_job()
        self.rebut(event="Decision02",finding="SUPPORTED")
        for change,want in [({"at":"2026-02-06T10:00:00Z"},"TIME_MISMATCH"),
                            ({"at":"2026-02-05T01:00:00+00:00"},"TIME_MISMATCH"),
                            ({"at":"-"},"UNKNOWN_TIME"),({"override":"corrected"},"OVERRIDE_UNEXPLAINED"),
                            ({"override":"corrected","reason":"修订依据"},"OVERRIDE_REVIEW"),
                            ({"parent":"other"},"NO_ACTUAL_RUN")]:
            self.traces(**change)
            row,roots,_=self.result()
            self.assertEqual((row["binding"],roots),(want,{"Seat"}))
        self.traces()
        raw=self.case/"usage.tsv"
        raw.write_text(raw.read_text().replace("engine-1","engine-2"))
        self.assertEqual(self.result()[0]["binding"],"UNVERIFIED_ORIGINAL")
        (self.job/"verification"/"Run01.tsv").write_text("changed")
        with self.assertRaisesRegex(ValueError,"USE_SOURCE_DRIFT"):
            self.result()

    def test_default_path_lens_counts_once_and_replay(self):
        self.setup_job(automatic=True,reader="probe")
        with patch.object(provider,"codex_opinion",side_effect=AssertionError), \
             patch.object(provider,"retrieve",side_effect=AssertionError):
            self.assertEqual(wf.advance(self.job,False,None),0)
            only=[r for r in sr.table(self.job/"research-1/results.tsv") if r["status"]=="OPINION"]
            self.assertEqual([r["method"] for r in only],["source-review"])
            self.rebut()
            later=self.case/"later.md"
            later.write_text(later.read_text().replace(WITNESS,WITNESS+"。["+only[0]["id"]+"] 引用范围待审。"))
            self.assertEqual(wf.advance(self.job,False,None),0)
            self.assertIn("Seat",next(r["reopen_roots"] for r in sr.table(self.job/"impact.tsv") if r["id"]=="Choice"))
            self.copy("update.tsv")
            self.assertEqual(wf.advance(self.job,False,None),0)
            self.assertEqual(wf.advance(self.job,True,None),0)
            self.assertIn("OPINION_LINKED",self.out.getvalue())
            (self.job/"assumption-update.tsv").write_text("forged")
            with self.assertRaisesRegex(ValueError,"ASSUMPTION_REPORT_DRIFT"):
                wf.advance(self.job,True,None)

    def test_user_off_and_self_cannot_claim_independent_return(self):
        self.setup_job(reader="other")
        with self.assertRaisesRegex(ValueError,"ADDITIONAL_READER_NOT_ALLOWED"):
            wf.advance(self.job,False,None)
        self.write("conditions.tsv",aa.CONDITIONS,[dict(self.item,reader="SELF")])
        self.assertEqual(wf.advance(self.job,False,None),0)
        self.assertFalse((self.job/"research-1").exists())
        self.assertIn("RESEARCH_OFF",self.out.getvalue())
        self.rebut()
        self.assertEqual(wf.advance(self.job,False,None),0)
        text=(DEMO/"records/update.tsv").read_text()
        (self.case/"update.tsv").write_text(text.replace("Seat\topen","Seat\tkeep"))
        with self.assertRaisesRegex(ValueError,"UNREVIEWED_ASSUMPTION"):
            wf.advance(self.job,False,None)
        self.assertFalse((self.case/"update.sha256").exists())

    def test_missing_reader_cannot_pass_and_late_assumption_cannot_be_inserted(self):
        self.setup_job(view=False)
        for group in ((),("later.md","challenge.tsv"),("update.tsv",)):
            self.copy(*group)
            wf.advance(self.job,False,None)
        self.assertEqual(wf.advance(self.job,True,None),2)
        self.assertIn("MISSING_VIEW",self.out.getvalue())
        self.write("conditions.tsv",aa.CONDITIONS,[self.item])
        with self.assertRaisesRegex(ValueError,"LATE_DECISION_FILE"):
            wf.advance(self.job,True,None)

    def test_other_workflow_statuses_cannot_hide_missing_lens(self):
        self.setup_job(view=False,extra="复核图纸公差，沿用原设计判据。")
        for group in ((),("later.md","challenge.tsv"),("update.tsv",)):
            self.copy(*group)
            wf.advance(self.job,False,None)
        self.assertEqual(wf.advance(self.job,True,None),2)
        self.assertIn("ENGINEERING_REVIEW SCOPE_ONLY",self.out.getvalue())
        self.assertIn("ASSUMPTION_AUDIT BLOCKED MISSING_VIEW",self.out.getvalue())

    def test_missing_component_in_decision_package_blocks_join(self):
        request=self.home/"request.md"
        request.write_text((DEMO/"change.md").read_text()+"\n关闭额外咨询。复核图纸。")
        with patch.object(wf,"ASSUMPTIONS",(*wf.ASSUMPTIONS,"missing.py")):
            wf.intake(self.job,request,[],None,"fixture","")
            for group in (("first.tsv","tasks.tsv"),("later.md","challenge.tsv"),("update.tsv",)):
                self.copy(*group)
                wf.advance(self.job,False,None)
            self.assertEqual(wf.advance(self.job,True,None),2)
            self.assertIn("ASSUMPTION_AUDIT BLOCKED MISSING_COMPONENT",self.out.getvalue())

    def test_model_permission_and_mixed_definition_requests(self):
        for order in ("关闭 Codex 内部第二意见","请不要再咨询次级模型","禁用Codex内部模型咨询"):
            self.assertTrue(wf.user_stops(order,"model"),order)
        for order in ("不要关闭 Codex 内部第二意见","关闭 Codex 内部第二意见吗？","不禁止次级模型"):
            self.assertFalse(wf.user_stops(order,"model"),order)
        for order in ("解释仿真结果，判断是否交付","解释旧模型含义并判断是否沿用"):
            self.assertEqual(wf.route(order)[0],"RESEARCH")
        self.assertEqual(wf.route("解释仿真的含义")[0],"SKIP")

    def test_board_requires_same_issue_revision_and_actual_receipt(self):
        self.setup_job()
        self.rebut()
        self.copy("update.tsv")
        aa.receipt(self.job,'update')
        log=self.home/"join"
        log.write_text(self.out.getvalue()+"\nFORMAL_REVIEW_ONLY. Product HOLD.\n")
        rows=[dict(id="entry",issue="ER-A",revision="R17",when=CUTOFF,
                   report="table",receipt="log",evidence="source")]
        index=self.home/"assumption-audits.tsv"
        index.write_text(aa.lines(board.AUDITS,rows))
        refs=dict(table=self.job/"assumption-update.tsv",log=log,source=self.case/"main.md")
        original=log.read_bytes()
        def show(rev="R17",state="退回",records=refs):
            issues=[dict(id="ER-A",status=state,blocker="test",history=[dict(revision=rev)])]
            alerts=[]
            board.condition_history(self.home,issues,records,{k:{} for k in refs},
                                    datetime.now(timezone.utc),alerts)
            return issues[0],alerts
        active,alerts=show()
        self.assertEqual(alerts,[])
        self.assertEqual(active["audits"][0]["claims"][0]["id"],"Axis")
        self.assertEqual(show("R18")[0]["status"],"受阻")
        self.assertEqual(show(state="通过")[0]["status"],"受阻")
        self.assertEqual(show(records={})[0]["status"],"受阻")
        log.write_bytes(original.replace(b"SHA256 ",b"SHA256 x"))
        self.assertTrue(show()[1])
        self.assertFalse(show()[0]["audits"][0]["claims"])

    def test_attachment_scope_and_reader_placeholders(self):
        request=self.home/"order.md"
        request.write_text("按附件执行。\n关闭额外咨询。")
        source=self.home/"input.md"
        source.write_text("估算额定载荷下寿命。")
        self.assertEqual(wf.intake(self.job,request,[source],None,"fixture",""),0)
        self.assertIn("SELF_ONLY",(self.job/"assumption-scope.tsv").read_text())
        row=dict(id="Life",reader="self",input=wf.digest((self.case/"main.md").read_bytes()),origin="NECESSARY",
                 anchor="估算额定载荷下寿命",purpose="评估可比性",premise="工况可比较",
                 expected="同一介质",counter="工作介质不同",effect="禁止套用",minimum="工况记录",joint="-")
        self.write("conditions.tsv",aa.CONDITIONS,[row])
        self.assertEqual(aa.check_return(self.case,False),"SELF")
        for reader in ("-","unknown","Scan","REVIEWER"):
            self.write("conditions.tsv",aa.CONDITIONS,[dict(row,reader=reader)])
            with self.assertRaisesRegex(ValueError,"INVALID_READER"):
                aa.check_return(self.case,True)

    def test_cannot_mask_side_effect_or_add_late_reading(self):
        self.setup_job()
        wf.advance(self.job,False,None)
        self.traces()
        self.rebut(finding="SUPPORTED",event="Decision02",targets="Seat,Place")
        self.observe("down")
        with self.assertRaisesRegex(ValueError,"INCONSISTENT_TARGET"):
            self.result()
        self.rebut(finding="SUPPORTED",event="Decision02")
        late=self.case/"readings.tsv"
        body=late.read_bytes()
        late.unlink()
        wf.advance(self.job,False,None)
        late.write_bytes(body)
        import research_trace
        with self.assertRaisesRegex(ValueError,"STALE_OR_MISSING readings.tsv"):
            research_trace.read_files(self.case,self.case/"impact.sha256","impact")

    def test_direction_cannot_be_inverted_and_category_cannot_be_invented(self):
        self.setup_job()
        self.traces()
        self.rebut(finding="SUPPORTED",event="Decision02")
        self.observe("down")
        a=self.item
        self.write("conditions.tsv",aa.CONDITIONS,[dict(a,expected=a["counter"],counter=a["expected"])])
        self.assertEqual(self.result()[0]["binding"],"MISMATCH_DIRECTION")
        self.write("conditions.tsv",aa.CONDITIONS,[a])
        witness=self.job/"verification"/"reading.txt"
        old=wf.digest(witness.read_bytes())
        witness.write_text(witness.read_text().replace("\tdown\n","\tup\n"))
        for path in (self.case/"readings.tsv",self.case/"usage.tsv",self.job/"verification/Run01.tsv",
                     self.job/"verification/Decision02.tsv"):
            path.write_text(path.read_text().replace(old,wf.digest(witness.read_bytes())))
        usage=sr.table(self.case/"usage.tsv")
        for record in usage:
            record["sha256"]=wf.digest((self.job/"verification"/record["source"]).read_bytes())
        self.write("usage.tsv",aa.USAGE,usage)
        self.assertEqual(self.result()[0]["binding"],"UNVERIFIED_CATEGORY")
        self.assertEqual(self.result()[1],{"Seat"})

    def test_explicit_branch_inside_chinese_sentence(self):
        choices=aa.alternatives("夹具可选用刚性夹紧或浮动夹紧。",{})
        self.assertEqual([c["anchor"] for c in choices],["可选用刚性夹紧或浮动夹紧"])

    def test_a_new_unrelated_report_cannot_overwrite_conflict(self):
        self.setup_job()
        self.rebut(finding="CONFLICT")
        self.copy("update.tsv")
        aa.receipt(self.job,"update")
        report=self.job/"assumption-update.tsv"
        log=self.home/"join"
        log.write_text(self.out.getvalue()+"\nFORMAL_REVIEW_ONLY. Product HOLD.\n")
        other=self.home/"different.tsv"
        row=sr.table(report)[0]
        other.write_text(aa.lines(aa.REPORT,[dict(row,id="Different",finding="SUPPORTED")]))
        other_log=self.home/"next.log"
        other_log.write_text(log.read_text().replace(wf.digest(report.read_bytes()),wf.digest(other.read_bytes())))
        rows=[dict(id="a",issue="ER-A",revision="R17",when=WHEN,report="table",receipt="log",evidence="source"),
              dict(id="b",issue="ER-A",revision="R17",when=CUTOFF,report="other",receipt="next",evidence="source")]
        (self.home/"assumption-audits.tsv").write_text(aa.lines(board.AUDITS,rows))
        refs=dict(table=report,log=log,source=self.case/"main.md",other=other,next=other_log)
        issues=[dict(id="ER-A",status="通过",blocker="test",history=[dict(revision="R17")])]
        events=[dict(issue="ER-A",revision="R17",action="ACCEPT",
                     when="2026-02-06T10:00:00+08:00",evidence="other")]
        alerts=[]
        board.condition_history(self.home,issues,refs,{k:{} for k in refs},datetime.now(timezone.utc),alerts,events=events)
        self.assertEqual(issues[0]["status"],"受阻")
        self.assertIn("Axis",alerts[0])
        self.assertNotIn("Different",alerts[0])
