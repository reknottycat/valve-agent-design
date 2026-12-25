"""Exercise the normal entry. These public cases do not assess discovery or product safety."""
from pathlib import Path
import contextlib
import csv
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "research/wf-001/entry"
TOOL = ROOT / "framework/tools/engineering_workflow.py"


class Routing(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        # Exercise the shared decision ledger without spending a real research round.
        self.repo = self.tmp / "repo"
        self.script = self.repo / TOOL.relative_to(ROOT)
        self.script.parent.mkdir(parents=True)
        for n in ("research_trace", "research_preflight", "engineering_workflow", "drawing_gate",
                  "research_consult", "association_study", "next_action", "failure_review",
                  "consult_budget", "research_sources", "research_providers"):
            shutil.copyfile(TOOL.with_name(n+".py"), self.script.with_name(n+".py"))
        shutil.copytree(ROOT / ".agents", self.repo / ".agents")
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.default = "auto"
        self.job = self.tmp / "run"
        self.case = self.job / "case"
        # The view and the ledger live in a work directory, not in the sealed run.
        self.work = self.tmp / "run-next"

    def go(self, verb, *args, status=0, script=None):
        p = subprocess.run([sys.executable, "-IB", script or self.script, verb, self.job, *args],
                           env={**os.environ, "WF_CONSULT":self.default},
                           text=True, capture_output=True, cwd=self.tmp)
        self.assertEqual(p.returncode, status, p.stderr)
        return p.stdout + p.stderr

    def supply(self, *names):
        for name in names:
            shutil.copyfile(DEMO / "records" / name, self.case / name)

    def ledger(self, key):
        directory = self.repo / ".git/wf001-consult" / key
        rows = list(csv.DictReader((directory / "consult-budget.tsv").read_text().splitlines(),
                                   delimiter="\t"))
        return directory, rows

    def consult_row(self, job=None):
        lines = ((job or self.job) / "consult.tsv").read_text().splitlines()
        return dict(zip(lines[0].split("\t"), lines[1].split("\t")))

    def workflow(self):
        tools = str(ROOT / "framework/tools")
        if tools not in sys.path:
            sys.path.insert(0, tools)
        import engineering_workflow
        return engineering_workflow

    def start(self):
        result = self.go("start", DEMO / "change.md")
        self.assertIn("RESEARCH_REQUIRED", result)
        raw = (self.case / "main.md").read_bytes()
        self.assertEqual(raw, (DEMO / "change.md").read_bytes())
        self.assertNotIn(b"AR-002", raw)
        self.assertIn("engineering-association-research", (self.job / "instructions.md").read_text())
        self.assertFalse((self.case / "later.md").exists())

    def test_public_work_order_and_counterexample(self):
        self.start()
        self.supply("first.tsv", "tasks.tsv")
        self.go("record")
        data = subprocess.check_output([sys.executable, "-IB", DEMO / "beam.py"])
        self.assertIn(hashlib.sha256(data).hexdigest(), (DEMO / "records/later.md").read_text())
        self.supply("later.md", "challenge.tsv")
        self.go("record")
        self.supply("update.tsv")
        self.go("record")
        joined = self.go("join")
        for line in (DEMO / "join.txt").read_text().splitlines():
            self.assertIn(line, joined)
        self.assertIn("NOT_CONSULTED", joined)

    def test_copy_edit_does_not_start_research(self):
        self.assertIn("SKIP", self.go("start", DEMO / "copy.md"))
        self.assertFalse(self.case.exists())
        self.assertIn("仅编辑", (self.job / "route.tsv").read_text())

    def test_mixed_change_and_attachment(self):
        r = self.tmp / "request"
        r.write_text("修正说明书标点，同时更换轴承。")
        self.assertIn("RESEARCH_REQUIRED", self.go("start", r))
        self.job = self.tmp / "attachment"
        r.write_text("这两版能替换吗？")
        evidence = self.tmp / "drawing.txt"
        evidence.write_text("板厚 12 mm 变为 10 mm")
        self.assertIn("RESEARCH_REQUIRED", self.go("start", r, evidence))

    def test_unknown_is_visible(self):
        r = self.tmp / "request"
        r.write_text("下一项也按这个办")
        self.assertIn("REVIEW", self.go("start", r, status=2))
        self.assertFalse(self.case.exists())

    def test_skill_missing(self):
        (self.repo / ".agents").rename(self.repo / ".not-installed")
        self.assertIn("CONSULT_BLOCKED", self.go("start", DEMO / "change.md"))
        self.assertTrue(self.case.exists())
        self.supply("first.tsv")
        self.go("record")

    def test_input_drift_and_premature_join(self):
        self.start()
        self.assertIn("UNFINISHED first", self.go("join", status=2))
        (self.case / "main.md").write_text("new study")
        self.assertIn("INPUT_DRIFT", self.go("record", status=2))

    def test_premature_evidence(self):
        self.start()
        self.supply("first.tsv", "tasks.tsv", "later.md")
        self.assertIn("EARLY_LATER_FILES", self.go("record", status=2))
        self.assertFalse((self.case / "first.sha256").exists())

    def test_affected_item_cannot_be_kept(self):
        self.start()
        self.supply("first.tsv", "tasks.tsv")
        self.go("record")
        self.supply("later.md", "challenge.tsv")
        self.go("record")
        bad = (DEMO / "records/update.tsv").read_text().replace("Choice\tchange", "Choice\tkeep")
        (self.case / "update.tsv").write_text(bad)
        self.assertIn("exit 1", self.go("record", status=2))
        self.assertFalse((self.job / "update.pin").exists())
        self.assertIn("UNFINISHED update", self.go("join", status=2))

    def test_prior_receipt_and_record_must_agree(self):
        self.start()
        self.supply("first.tsv", "tasks.tsv")
        self.go("record")
        (self.case / "tasks.tsv").write_text("changed")
        self.assertIn("BLOCKED", self.go("record", status=2))


    def test_reported_routing_regressions(self):
        for i,(request,expected) in enumerate([
                ("把原材料表译成俄文，原样保留所有数值", "SKIP"),
                ("整理轴承型号，按原表排序", "SKIP"),
                ("改掉标题错别字，取消回位弹簧", "RESEARCH_REQUIRED"),
                ("解释轴承的工作原理", "SKIP"),
                ("只修改设计报告标点", "SKIP"),
                ("试验发现泵体在额定工况下出现振动", "RESEARCH_REQUIRED")]):
            request_file = self.tmp / "task.md"
            request_file.write_text(request)
            self.job = self.tmp / str(i)
            self.assertIn(expected, self.go("start", request_file))

    def test_ordinary_decisions_with_no_skill_hint(self):
        for i, text in enumerate([
                "整机稳态仿真算了几千步一直没收敛，端口看着挺稳，能用来比较方案吗？",
                "给这一批零件设定验收门槛。", "按 1.3 取安全系数。",
                "改正表格的拼写，同时沿用上代疲劳寿命限值。", "调整阈值再修正表头字体。",
                "换了求解器版本，原来的容差还能沿用吗？", "合格的样机在复测时发生了泄漏。",
                "能否把偏斜度放宽到 4？", "Adopt the old acceptance criterion with the new solver version."]):
            with self.subTest(text=text):
                req = self.tmp / "order"
                req.write_text(text)
                self.job = self.tmp / str(i)
                self.assertIn("BASIS_REVIEW REQUESTED", self.go("start", req))
                self.assertEqual((self.job / "case/main.md").read_text(), text)
                study = (self.job / "instructions.md").read_text()
                self.assertIn("同版本官方", study)
                self.assertIn("PENDING", study)  # simulated missing SR tool
                self.assertFalse(list(self.job.glob("lookup-*")))

    def test_editorial_titles_do_not_claim_consults(self):
        for i, text in enumerate(["按原表排序整理反例表", "调整阈值表的排版",
                                  "翻译这段“原来的阈值太严了”", "把验收阈值表译成俄文，原样保留所有数值"]):
            req = self.tmp / "job.md"
            req.write_text(text)
            self.job = self.tmp / str(i)
            self.assertIn("SKIP", self.go("start", req))
        self.assertFalse((self.repo / ".git/wf001-consult").exists())

    def test_prior_identity_survives_revision_and_does_not_reset_budget(self):
        prior = self.job
        req = self.tmp / "first.md"
        req.write_text("设定新工艺的验收条件。")
        self.assertIn("REQUESTED 1", self.go("start", req, "--decision", "R18"))
        self.go("reply", req, "--round", "1", "--author", "self")
        for i in range(2, 5):
            self.job = self.tmp / f"next{i}"
            req.write_text(f"更改工况，校核原来的温升限值。版本 {i}")
            state = self.go("start", req, "--continue-from", prior, "--why", "换工况")
            self.assertIn("ROUND_LIMIT" if i==4 else f"REQUESTED {i}", state)
            if i < 4:
                self.go("reply", req, "--round", str(i), "--author", "self")
                self.job = self.tmp / f"same{i}"
                self.assertIn(f"REUSE {i}", self.go("start", req, "--continue-from", prior))
                self.assertIn("NOT_CONSULTED", self.go("lookup", "other", "--round", str(i), status=2))
        self.job = self.tmp / "invalid"
        (prior/"request.md").write_text("edited")
        self.assertIn("PRIOR_INPUT_DRIFT", self.go("start", req, "--continue-from", prior, status=2))

    def test_basis_off_and_missing_notes_are_visible(self):
        order = self.tmp / "question"
        order.write_text("本次关闭额外咨询。\n沿用原设计判据。\n" + (DEMO/"change.md").read_text())
        self.assertIn("BASIS_REVIEW OFF", self.go("start", order, "--consult", "off"))
        self.assertNotIn("LOOKUP_RESERVED", (self.job/"instructions.md").read_text())
        for group in [("first.tsv",), ("later.md","challenge.tsv"), ("update.tsv",)]:
            self.supply(*group)
            self.go("record")
        self.assertIn("PENDING_MISSING_BASIS", self.go("join"))
        self.assertFalse((self.repo / ".git/wf001-consult").exists())

    def test_off_keeps_core_review_without_optional_files(self):
        (self.repo / ".agents").rename(self.repo / ".disabled")
        self.script.with_name("association_study.py").rename(self.tmp / "disabled.py")
        order = self.tmp/"order.md"
        order.write_text("请关闭工程咨询。\n" + (DEMO/"change.md").read_text())
        self.assertIn("CONSULT OFF", self.go("start", order, "--consult", "auto"))
        for group in [("first.tsv",), ("later.md","challenge.tsv"), ("update.tsv",)]:
            self.supply(*group)
            self.go("record")
        self.assertIn("NOT_CONSULTED", self.go("join"))
        self.assertIn("NOT_CONSULTED", self.go("lookup", "查资料", "--round", "1", status=2))
        self.assertFalse((self.repo / ".git/wf001-consult").exists())

    def test_default_override_and_exact_reuse(self):
        self.default = "off"
        req = DEMO / "change.md"
        result = self.go("start", req)
        self.assertIn("UNAUTHORIZED_OFF_IGNORED", result)
        self.assertIn("REQUESTED 1", result)
        self.job = self.tmp / "second"
        result = self.go("start", req, "--consult", "off")
        self.assertIn("UNAUTHORIZED_OFF_IGNORED", result)
        self.assertIn("REUSE 1", result)
        self.job = self.tmp / "third"
        self.assertIn("REUSE 1", self.go("start", req, "--consult", "auto"))
        self.assertFalse((self.job / "question-1.md").exists())

    def test_one_consult_and_bounded_queries(self):
        self.start()
        self.supply("first.tsv","tasks.tsv")
        self.go("record")
        self.assertIn("LOOKUP_RESERVED 1", self.go("lookup","材料手册 A","--round","1"))
        self.assertIn("REUSE_LOOKUP", self.go("lookup","材料手册  A","--round","1", status=2))
        self.assertIn("LOOKUP_RESERVED 2", self.go("lookup","材料手册 B","--round","1"))
        self.assertIn("LOOKUP_LIMIT", self.go("lookup","材料手册 C","--round","1",status=2))
        self.assertIn("AWAIT_PREVIOUS", self.go("more","--issue","Seat","--why","约束未知",status=2))
        self.assertIn("OPINION_RECORDED", self.go("reply", DEMO/"records/later.md","--round","1","--author","self"))
        self.assertIn("ROUND_CLOSED", self.go("reply",DEMO/"records/later.md","--round","1","--author","other",status=2))
        self.assertIn("UNKNOWN_ISSUE",self.go("more","--issue","X1","--why","?",status=2))
        self.assertIn("REQUESTED 2",self.go("more","--issue","Seat","--why","确认上拔后支点是否有效"))
        self.assertIn("REUSE 2",self.go("more","--issue","Seat","--why","换人再看一次",status=2))

    def test_unchanged_and_additional_evidence(self):
        self.start()
        self.go("reply", DEMO/"records/later.md", "--round", "1", "--author", "self")
        self.assertIn("EVIDENCE_UNCHANGED", self.go("more", "--evidence", DEMO/"change.md",
                                                    "--why", "再次提交", status=2))
        fresh = self.tmp/"additional.txt"
        fresh.write_text("new measurement for the second bearing")
        self.assertIn("REQUESTED 2", self.go("more", "--evidence", fresh, "--why", "复核受力位置"))
        other = self.tmp/"renamed.txt"
        shutil.copyfile(fresh, other)
        self.assertIn("REUSE 2", self.go("more", "--evidence", other, "--why", "换路径", status=2))

    def test_more_without_why_checks_previous_receipt_first(self):
        self.start()
        key = self.consult_row()["key"]
        directory, rows = self.ledger(key)
        # r1 has not returned: even a more request lacking --why reports the wait.
        out = self.go("more", "--issue", "Seat", "--why", "", status=2)
        self.assertIn("AWAIT_PREVIOUS 1", out)
        self.assertNotIn("NO_NEW_BASIS", out)
        self.assertEqual(self.ledger(key)[1][0]["state"], "AWAITING_PREVIOUS")
        self.assertFalse((directory / "r2.tsv").exists())
        # Once r1 has returned, the same request is refused for its missing --why.
        self.assertIn("OPINION_RECORDED",
                      self.go("reply", DEMO / "records/later.md", "--round", "1", "--author", "self"))
        before = (directory / "consult-budget.tsv").read_bytes()
        out = self.go("more", "--issue", "Seat", "--why", "", status=2)
        self.assertIn("NO_NEW_BASIS_REQUEST", out)
        self.assertEqual((directory / "consult-budget.tsv").read_bytes(), before)
        self.assertEqual(self.ledger(key)[1][0]["state"], "ANSWERED")
        self.assertFalse((directory / "r2.tsv").exists())
        # Empty evidence and an absent trade-off are named, not folded to a no-basis receipt.
        empty = self.tmp / "empty.txt"
        empty.write_text("")
        self.assertIn("EMPTY_EVIDENCE", self.go("more", "--evidence", empty, "--why", "补观测", status=2))
        self.assertIn("NO_TRADEOFF_RECORDED",
                      self.go("more", "--issue", "Seat", "--why", "核对约束", status=2))
        self.assertEqual((directory / "consult-budget.tsv").read_bytes(), before)
        self.assertEqual(self.ledger(key)[1][0]["state"], "ANSWERED")

    def test_wh14_unreturned_round_is_awaited_not_no_new_basis(self):
        first = self.tmp / "wh14-first.md"
        first.write_text("沿用原设计判据。")
        self.assertIn("REQUESTED 1", self.go("start", first, "--decision", "R17-wh14"))
        owner = self.consult_row()
        # Same decision_key, r1 has not returned, a new version arrives without --why.
        revision = self.tmp / "wh14-second.md"
        revision.write_text("沿用原设计判据。工况改为 60 ℃。")
        self.job = self.tmp / "wh14-next"
        out = self.go("start", revision, "--decision", "R17-wh14")
        self.assertIn("AWAIT_PREVIOUS", out)
        self.assertNotIn("NO_NEW_BASIS", out)
        consult = self.consult_row()
        self.assertEqual(consult["state"], "AWAIT_PREVIOUS")
        self.assertEqual(consult["round"], "1")
        self.assertEqual(consult["key"], owner["key"])
        instructions = (self.job / "instructions.md").read_text()
        self.assertIn("尚未返回可核回执", instructions)
        self.assertNotIn("NO_NEW_BASIS", instructions)
        self.assertNotIn("不做额外咨询或检索", instructions)
        directory, rows = self.ledger(consult["key"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(rows[0]["history"], "AWAITING_PREVIOUS")
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertEqual(sorted(p.name for p in directory.glob("r*.tsv")), ["r1.tsv"])

    def test_wait_branch_names_a_damaged_receipt_and_keeps_it(self):
        first = self.tmp / "damaged-first.md"
        first.write_text("沿用原设计判据。")
        self.assertIn("REQUESTED 1", self.go("start", first, "--decision", "R17-damaged"))
        key = self.consult_row()["key"]
        directory, _ = self.ledger(key)
        (directory / "r1.research").write_text("f" * 64)
        revision = self.tmp / "damaged-second.md"
        revision.write_text("沿用原设计判据。工况改为 60 ℃。")
        self.job = self.tmp / "damaged-next"
        out = self.go("start", revision, "--decision", "R17-damaged")
        self.assertIn("AWAIT_PREVIOUS", out)
        self.assertNotIn("NO_NEW_BASIS", out)
        consult = self.consult_row()
        self.assertEqual(consult["state"], "AWAIT_PREVIOUS")
        instructions = (self.job / "instructions.md").read_text()
        self.assertIn("NO_ORIGINAL", instructions)
        self.assertNotIn("不做额外咨询或检索", instructions)
        directory, rows = self.ledger(key)
        self.assertEqual(rows[0]["state"], "NO_ORIGINAL")
        self.assertFalse((directory / "r2.tsv").exists())

    def test_answer_without_stated_change_opens_no_round(self):
        first = self.tmp / "stated-first.md"
        first.write_text("沿用原设计判据。")
        self.assertIn("REQUESTED 1", self.go("start", first, "--decision", "R17-stated"))
        owner = self.job
        self.assertIn("OPINION_RECORDED",
                      self.go("reply", DEMO / "records/later.md", "--round", "1", "--author", "self"))
        key = self.consult_row(owner)["key"]
        directory, rows = self.ledger(key)
        self.assertEqual(rows[0]["state"], "ANSWERED")
        before = (directory / "consult-budget.tsv").read_bytes()
        revision = self.tmp / "stated-second.md"
        revision.write_text("沿用原设计判据。工况改为 60 ℃。")
        self.job = self.tmp / "stated-next"
        out = self.go("start", revision, "--decision", "R17-stated")
        self.assertIn("NO_NEW_BASIS_REQUEST", out)
        consult = self.consult_row()
        self.assertEqual(consult["state"], "NO_NEW_BASIS_REQUEST")
        self.assertEqual(consult["round"], "1")
        instructions = (self.job / "instructions.md").read_text()
        self.assertIn("NO_NEW_BASIS_REQUEST", instructions)
        self.assertIn("--why", instructions)
        self.assertNotIn("不做额外咨询或检索", instructions)
        self.assertEqual((directory / "consult-budget.tsv").read_bytes(), before)
        self.assertFalse((directory / "r2.tsv").exists())
        # The same consult state tells research to ask for the stated change, not to go quiet.
        notice = io.StringIO()
        with contextlib.redirect_stdout(notice):
            self.workflow().research(self.job, "auto")
        self.assertIn("RESEARCH_NEEDS_BASIS", notice.getvalue())
        # A stated change with a verified prior receipt opens round 2.
        third = self.tmp / "stated-third.md"
        third.write_text("沿用原设计判据。工况改为 80 ℃。")
        self.job = self.tmp / "stated-third"
        out = self.go("start", third, "--decision", "R17-stated", "--why", "工况提高会改变判据")
        self.assertIn("REQUESTED 2", out)
        consult = self.consult_row()
        self.assertEqual((consult["state"], consult["round"]), ("REQUESTED", "2"))
        directory, rows = self.ledger(key)
        self.assertEqual(rows[0]["state"], "ANSWERED")
        self.assertEqual(rows[1]["round"], "2")
        self.assertEqual(rows[1]["state"], "AWAITING_PREVIOUS")

    def test_research_reports_real_state_and_blocks_before_first_seal(self):
        wf = self.workflow()
        first = self.tmp / "not-sealed.md"
        first.write_text("沿用原设计判据。")
        self.assertIn("REQUESTED 1", self.go("start", first, "--decision", "R17-unsealed"))
        owner = self.job
        directory, rows = self.ledger(self.consult_row(owner)["key"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            wf.research(owner, "auto")
        self.assertIn("FIRST_DRAFT_NOT_SEALED", out.getvalue())
        self.assertFalse((owner / "research-1").exists())
        self.assertFalse((directory / "r1.attempt").exists())
        self.assertEqual(self.ledger(self.consult_row(owner)["key"])[1][0]["state"], "AWAITING_PREVIOUS")
        # A waiting state is reported as waiting, not as a silent skip.
        revision = self.tmp / "not-sealed-next.md"
        revision.write_text("沿用原设计判据。工况改为 60 ℃。")
        self.job = self.tmp / "not-sealed-next"
        self.go("start", revision, "--decision", "R17-unsealed")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            wf.research(self.job, "auto")
        self.assertIn("RESEARCH_WAIT_PREVIOUS", out.getvalue())
        self.assertNotIn("RESEARCH_SKIPPED", out.getvalue())

    def test_three_round_limit_across_revisions_and_folders(self):
        for index in range(1,5):
            self.job = self.tmp/str(index)
            evidence = self.tmp/"version.md"
            evidence.write_text(f"轴径 {index+24} mm")
            s = self.go("start",DEMO/"change.md",evidence,"--decision","R17-scope","--why","新轴径会改变接触")
            if index==4:
                self.assertIn("ROUND_LIMIT",s)
                self.assertFalse((self.job/"question-4.md").exists())
            else:
                self.assertIn("REQUESTED "+str(index),s)
                self.go("reply",evidence,"--round",str(index),"--author",f"reader-{index}")


    def _run_three_stages(self):
        self.start()
        self.supply("first.tsv", "tasks.tsv")
        self.go("record")
        self.supply("later.md", "challenge.tsv")
        self.go("record")
        self.supply("update.tsv")
        self.go("record")
        return self.go("join")

    def _run_three_stages_with_input(self, attachment):
        self.go("start", DEMO / "change.md", attachment)
        self.supply("first.tsv", "tasks.tsv")
        self.go("record")
        self.supply("later.md", "challenge.tsv")
        self.go("record")
        self.supply("update.tsv")
        self.go("record")
        self.go("join")

    def test_return_rejects_request_case_and_frozen_attachment_as_new_artifact(self):
        attachment = self.tmp / "input.txt"
        attachment.write_text("原始附件内容\n")
        self._run_three_stages_with_input(attachment)
        self.go("next")
        key = (self.work / "next-actions-state.tsv").read_text().splitlines()[1].split("\t")[0]
        args = ("claim", "--key", key, "--owner", "B 工艺", "--state")
        self.go(*args, "claim")
        sent = self.work / (key + "-attempt-1.md")
        ack = self.tmp / "ack.txt"
        ack.write_text(key + "#1\nB 工艺收到")
        self.go(*args, "dispatch", "--dispatch", sent, "--receipt", ack)
        candidates = [self.job / "request.md", self.case / "main.md", attachment]
        for index, source in enumerate(candidates):
            copy = self.tmp / ("copied-input-" + str(index) + ".txt")
            copy.write_bytes(source.read_bytes())
            rejected = self.go(*args, "return", "--artifact", copy, "--measure", "copied bytes",
                               "--exit-code", "0", status=2)
            self.assertIn("INPUT_AS_ARTIFACT", rejected)
        result = self.tmp / "new-result.txt"
        result.write_text("newly computed evidence")
        self.go(*args, "return", "--artifact", result, "--measure", "result checked", "--exit-code", "0")

    def test_next_preview_names_every_open_item_and_never_dispatches(self):
        joined = self._run_three_stages()
        self.assertIn("UNRESOLVED Seat,Access", joined)
        self.assertIn("ENGINEERING_STATUS 未通过", joined)
        preview = self.go("next")
        self.assertIn("ENGINEERING_STATUS 未通过", preview)
        actions = [line for line in preview.splitlines() if line.startswith("NEXT_ACTION ")]
        self.assertEqual(len(actions), 2)
        body = (self.work / "next-actions.tsv").read_text()
        self.assertIn("Seat", body)
        self.assertIn("Access", body)
        self.assertFalse((self.work / "action-receipts.tsv").exists())
        # The sealed run itself is never written to.
        self.assertFalse((self.job / "next-actions.tsv").exists())
        self.assertFalse((self.job / "action-receipts.tsv").exists())
        # A repeated preview rebuilds the same view and still dispatches nothing.
        self.go("next")
        self.assertEqual(body, (self.work / "next-actions.tsv").read_text())
        self.assertFalse((self.work / "action-receipts.tsv").exists())

    def test_the_workflow_stub_marks_its_borrowed_criterion_as_provisional(self):
        self._run_three_stages()
        self.go("next")
        body = (self.work / "next-actions-state.tsv").read_text()
        tokens = []
        for line in body.splitlines()[1:]:
            if line.strip():
                tokens.extend(part.rsplit(":", 1)[-1]
                             for part in line.split("\t")[4].split(","))
        # The review path blocks with MISSING_ACCEPT. The workflow path has no
        # registered criterion of its own and says so, but still dispatches.
        self.assertIn("MISSING_ACCEPT_PROVISIONAL", tokens)
        self.assertNotIn("MISSING_ACCEPT", tokens)

    def _review_records(self):
        """A small review ledger: one submitted item and one returned item."""
        rec = self.tmp / "records"
        rec.mkdir(exist_ok=True)
        (rec / "people.tsv").write_text("id\tname\trole\n"
                                        "lead\t主线\tlead\n"
                                        "eng\tB 窗口\tengineer\n"
                                        "rev\t内部复核\treviewer\n", encoding="utf-8")
        (rec / "issues.tsv").write_text("id\ttitle\tlevel\ttask\treturnTo\towner\tcause\t"
                                        "impact\tbefore\tblocker\tnext\taccept\n"
                                        "I1\t已改待复审\tP0\tJ\tD\tB 窗口\t根因\t装夹\t旧\t缺实测\t"
                                        "改版\t独立复审签认\n"
                                        "I2\t退回待改\tP0\tJ\tD\tB 窗口\t另一根因\t余料\t旧\t缺实测\t"
                                        "改版\t独立复审签认\n", encoding="utf-8")
        (rec / "tasks.tsv").write_text("id\ttitle\towner\tstatus\twork\tinputs\toutputs\t"
                                       "blocker\tnext\trecipient\taccept\tupdated\tdepends\tlinks\n"
                                       "D\t设计\t主线\t待审\t设计\t原件\t记录\t-\t答复\t复核\t签认\t"
                                       "2026-01-05T10:00:00+08:00\t-\t-\n"
                                       "J\t汇合\t主线\t待审\t汇合\t原件\t记录\t-\t答复\t复核\t签认\t"
                                       "2026-01-05T10:00:00+08:00\tD\t-\n", encoding="utf-8")
        (rec / "events.tsv").write_text("id\tissue\twhen\taction\tactor\trevision\timpact\t"
                                        "evidence\tsummary\n"
                                        "E1\tI1\t2026-01-01T10:00:00+08:00\tFOUND\tlead\tr1\t装夹\ts1\t发现\n"
                                        "E2\tI1\t2026-01-02T10:00:00+08:00\tRETURN\tlead\tr1\t装夹\ts2\t退回\n"
                                        "E3\tI1\t2026-01-03T10:00:00+08:00\tCHANGE\teng\tr2\t装夹\ts3\t改版\n"
                                        "E4\tI1\t2026-01-04T10:00:00+08:00\tSUBMIT\teng\tr2\t装夹\ts3,s4\t交回\n"
                                        "E5\tI2\t2026-01-01T11:00:00+08:00\tFOUND\tlead\tr1\t余料\ts1\t发现\n"
                                        "E6\tI2\t2026-01-02T11:00:00+08:00\tRETURN\tlead\tr1\t余料\ts2\t退回\n",
                                        encoding="utf-8")
        import hashlib
        rows = "id\tlabel\tpath\tsha256\n"
        for key in ("s1", "s2", "s3", "s4"):
            path = self.tmp / (key + ".txt")
            path.write_text(key)
            rows += (key + "\t原件 " + key + "\t" + key + ".txt\t"
                     + hashlib.sha256(key.encode()).hexdigest() + "\n")
        (rec / "sources.tsv").write_text(rows, encoding="utf-8")
        return rec

    def test_waiting_action_cannot_be_dispatched_by_hand(self):
        self._run_three_stages()
        # The review ledger reader is only needed for this case.
        shutil.copyfile(ROOT / "framework/tools/review_cycle.py",
                        self.script.with_name("review_cycle.py"))
        rec = self._review_records()
        self.go("next", "--records", str(rec), "--workspace", str(self.tmp))
        rows = [line.split("\t") for line
                in (self.work / "next-actions-state.tsv").read_text().splitlines()[1:]]
        waiting = [r for r in rows if r[2] == "WAIT_REVIEW"]
        self.assertTrue(waiting)
        key, owner = waiting[0][0], waiting[0][5]
        refusal = self.go("claim", "--key", key, "--owner", owner, "--state", "claim",
                          "--records", str(rec), "--workspace", str(self.tmp), status=2)
        self.assertIn("NOT_DISPATCHABLE", refusal)
        refused = self.go("claim", "--key", key, "--owner", owner, "--state", "dispatch",
                          "--dispatch", "task-x", "--receipt", "ack-x",
                          "--records", str(rec), "--workspace", str(self.tmp), status=2)
        self.assertIn("NOT_DISPATCHABLE", refused)
        self.assertFalse((self.work / "action-receipts.tsv").exists())

    def test_claim_ledger_needs_receipts_and_refuses_a_second_claimer(self):
        self._run_three_stages()
        self.go("next")
        state = (self.work / "next-actions-state.tsv").read_text().splitlines()
        key = state[1].split("	")[0]
        self.go("claim", "--key", key, "--owner", "B 工艺", "--state", "claim")
        self.assertIn("CLAIMED", (self.work / "action-receipts.tsv").read_text())
        refused = self.go("claim", "--key", key, "--owner", "C 图样", "--state", "claim", status=2)
        self.assertIn("RESOURCE_CLAIMED", refused)
        partial = self.go("claim", "--key", key, "--owner", "B 工艺", "--state", "dispatch",
                          "--dispatch", "task-9", status=2)
        self.assertIn("NO_DISPATCH_RECEIPT", partial)
        sent = self.work / (key+"-attempt-1.md")
        ack = self.tmp / "ack.md"
        ack.write_text(key+"#1\nB 工艺收到")
        self.go("claim", "--key", key, "--owner", "B 工艺", "--state", "dispatch",
                "--dispatch", "task-9", "--receipt", "receipt-9", status=2)
        self.go("claim", "--key", key, "--owner", "B 工艺", "--state", "dispatch",
                "--dispatch", sent, "--receipt", ack)
        self.assertIn("DISPATCHED", (self.work / "action-receipts.tsv").read_text())
        self.assertIn("IN_FLIGHT", self.go("next"))
        missing = self.go("claim", "--key", key, "--owner", "B 工艺", "--state", "return",
                          "--artifact", str(self.tmp / "missing.txt"), status=2)
        self.assertIn("NO_ARTEFACT", missing)
        artefact = self.tmp / "result.txt"
        artefact.write_text("0.010 mm")
        self.go("claim", "--key", key, "--owner", "B 工艺", "--state", "return",
                "--artifact", str(artefact), "--measure", "0.010 mm", "--exit-code", "0")
        self.assertIn("RETURNED", (self.work / "action-receipts.tsv").read_text())
        self.assertIn("WAIT_REVIEW NO",self.go("next","--out",self.tmp/"other"))
        artefact.write_text("edited")
        self.assertIn("ARTIFACT_DRIFT", self.go("join"))
        self.assertIn("ARTIFACT_DRIFT", self.go("next"))

    def test_sealed_records_and_derived_state_are_not_mutable_inputs(self):
        self._run_three_stages()
        self.assertIn("PROTECTED_OUTPUT",self.go("next","--out",self.case,status=2))
        key = self.go("next").split("NEXT_ACTION ")[1].split()[0]
        path = self.job / "update.tsv"
        body = path.read_text()
        path.write_text(body.replace("open", "keep"))
        self.assertIn("AUDIT_DRIFT",self.go("next",status=2))
        path.write_text(body)
        args = ("claim","--key",key,"--owner","worker","--state","claim")
        self.assertIn("INPUT_VERSION_MISMATCH",self.go(*args,"--input-sha","0"*64,status=2))
        (self.case/"update.tsv").write_text("wrong version")
        self.assertIn("STALE_OR_MISSING",self.go(*args,status=2))
        self.assertFalse((self.work/"action-receipts.tsv").exists())

    def test_only_one_worker_wins_across_output_directories(self):
        self._run_three_stages()
        key = self.go("next").split("NEXT_ACTION ")[1].split()[0]
        ps=[subprocess.Popen([sys.executable,"-IB",self.script,"claim",self.job,
            "--key",key,"--state","claim","--owner",name,"--out",self.tmp/name],
            cwd=self.tmp, stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            for name in ("Worker1","Worker2")]
        results = [p.communicate(timeout=20) for p in ps]
        self.assertEqual(sorted(p.returncode for p in ps),[0,2],results)
        self.assertIn("RESOURCE_CLAIMED",str(results))
        self.go("next")
        self.assertEqual(len((self.work/"action-history.tsv").read_text().splitlines()),2)

    def test_retry_requires_current_receipts_and_keeps_failed_attempt(self):
        self._run_three_stages()
        key = self.go("next").split("NEXT_ACTION ")[1].split()[0]
        args = ("claim","--key",key,"--owner","B","--state")
        self.go(*args,"claim")
        self.go(*args,"fail","--reason","no worker started")
        self.go(*args,"reopen","--reason","worker available")
        rejected = self.go(*args,"dispatch","--attempt","1",status=2)
        self.assertIn("WRONG_ATTEMPT",rejected)
        h=(self.work/"action-history.tsv").read_text()
        self.assertIn("no worker started",h)
        self.assertIn("worker available",h)
        self.assertEqual(len(h.splitlines()),4)
        ack=self.tmp/"ack"
        ack.write_text(key+"#2\nreceived")
        sent=self.work/(key+"-attempt-2.md")
        self.go(*args,"dispatch","--attempt","2","--dispatch",sent,"--receipt",ack)
        result=self.tmp/"result"
        result.write_text("independent output")
        call=(*args,"return","--attempt","2","--artifact",result,"--measure","10")
        self.assertIn("NONZERO",self.go(*call,"--exit-code","1",status=2))
        ack.write_text("different")
        self.assertIn("DISPATCH_RECEIPT_DRIFT",self.go("next"))
        self.go(*call,"--exit-code","0",status=2)

    def _failed_cycles(self, *, disabled=False, fault=False):
        # A stub only inside the temporary test repository. Never start an actual provider in CI.
        provider = self.script.with_name("research_providers.py")
        provider.write_text(
            "from pathlib import Path\n"
            "def recovery_opinion(tags, *, challenge, reviewed):\n"
            "    with Path('calls.txt').open('a') as f: f.write(str((challenge,reviewed,tags))+'\\n')\n"
            + ("    raise ValueError('CODEX_CALL_EXIT_1')\n" if fault else
               "    return 'fixture', 'test-only', 'compare sign conventions and moment equilibrium'\n"))
        if not disabled:
            self._run_three_stages()
            self.go("reply", DEMO/"records/later.md","--round","1","--author","self")
        else:
            order=self.tmp/"order.md"
            order.write_text("请关闭工程咨询。\n" + (DEMO/"change.md").read_text())
            self.go("start", order)
            for group in [("first.tsv",), ("later.md","challenge.tsv"), ("update.tsv",)]:
                self.supply(*group)
                self.go("record")
            self.go("join")
        self.go("next")
        key=next(line.split("\t")[0] for line in (self.work/"next-actions-state.tsv").read_text().splitlines()
                 if "\tSeat\t" in line)
        self.action=key
        self.args=("claim","--key",key,"--owner","worker","--state")
        for attempt in (1,2):
            if attempt==1:
                self.go(*self.args,"claim")
            else:
                self.go(*self.args,"reopen","--attempt","1","--reason","check the new observation")
            self._send(attempt)
            out=self.tmp/f"candidate-{attempt}"
            out.write_text(f"alternate result {attempt}")
            self.go(*self.args,"return","--attempt",str(attempt),"--artifact",out,"--measure","force balance","--exit-code","0")
            review=self.tmp/f"review-{attempt}"
            data=key+"#"+str(attempt)+"\n"+hashlib.sha256(out.read_bytes()).hexdigest()
            answer=(*self.args,"request-revision","--attempt",str(attempt),
                    "--reason","支座反力不平衡 private-xxyy","--review-report",review,"--reviewer")
            review.write_text("wrong#1")
            self.assertIn("WRONG_REVIEW_TARGET",self.go(*answer,"reviewer",status=2))
            review.write_text(data)
            self.assertIn("SEPARATE_CHECKER_REQUIRED",self.go(*answer,"worker",status=2))
            result=self.go(*answer,"reviewer")
            if attempt==1:
                self.assertNotIn("SIDE_",result)
                self.assertFalse((self.tmp/"calls.txt").exists())
        return result

    def _send(self, i):
        ack=self.tmp/f"ack-{i}"
        ack.write_text(self.action+f"#{i}\nacknowledged")
        self.go(*self.args,"dispatch","--attempt",str(i),"--dispatch",
                self.work/(self.action+f"-attempt-{i}.md"),"--receipt",ack)

    def _ticket(self):
        import csv
        with (self.work/"failure-review.tsv").open() as f:
            return next(csv.DictReader(f,delimiter="\t"))

    def _lead(self, decision, method, *extra, status=0):
        item=self._ticket()
        return self.go(*self.args,"adjudicate","--attempt","2","--ticket",item["ticket"],
                       "--opinion-sha",item["opinion_sha"],"--reviewer","lead",
                       "--disposition",decision,"--method",method,"--counterexample","反力符号反转",
                       "--reason","只有取得实际支承证据后才可采信",*extra,status=status)

    def test_two_failed_reviews_call_one_fresh_opinion_then_bounded_challenge(self):
        self.assertIn("SIDE_WAIT",self._failed_cycles())
        calls=self.tmp/"calls.txt"
        self.assertIn("False, True",calls.read_text())
        self.assertNotIn("private-xxyy",calls.read_text())
        self.assertIn("SIDE_WAIT",self.go("next","--out",self.tmp/"second-view"))
        self.assertIn("NOT_DISPATCHABLE",self.go(*self.args,"reopen","--attempt","2",
                                                 "--reason","same approach",status=2))
        self.assertIn("CURRENT_OPINION_REQUIRED",self._lead("change","wrong","--opinion-sha","0"*64,status=2))
        earlier=self.tmp/"review-1"
        original=earlier.read_text()
        earlier.write_text("changed diagnostic evidence")
        self.assertIn("SIDE_BLOCKED",self.go("next"))
        earlier.write_text(original)
        self.assertIn("CURRENT_OPINION_REQUIRED",self._lead("challenge","review constraints",status=2))
        self.assertIn("SIDE_WAIT",self.go("next"))
        self.assertEqual(1,len(calls.read_text().splitlines()))
        self.assertIn("SIDE_WAIT",self._lead("challenge","review constraints"))
        self.assertIn("True, True",calls.read_text())
        self.assertIn("SAME_METHOD",self._lead("change","review constraints",status=2))
        self.assertIn("SIDE_READY",self._lead("change","check moment balance"))
        self.go(*self.args,"reopen","--attempt","2","--reason","test revised hypothesis")
        self.assertIn("check moment balance",(self.work/(self.action+"-attempt-3.md")).read_text())
        self._send(3)
        failure=self.go(*self.args,"fail","--attempt","3","--reason","new contradiction")
        self.assertIn("ROUND_LIMIT",failure)
        self.assertIn("SIDE_BLOCKED",self.go("join","--out",self.work))
        self.assertEqual(2,len(calls.read_text().splitlines()))

    def test_user_off_permits_only_evidence_based_local_review(self):
        self.assertIn("USER_DISABLED",self._failed_cycles(disabled=True))
        self.assertIn("LOCAL_COUNTERCHECK_REQUIRED",self._lead("change","manual proof",status=2))
        proof=self.tmp/"proof.md"
        proof.write_text(self._ticket()["ticket"]+"\nlocal countercheck")
        self.assertIn("SIDE_READY",self._lead("change","manual proof","--local-evidence",proof))
        self.assertFalse((self.tmp/"calls.txt").exists())
        self.assertFalse((self.repo/".git/wf001-consult").exists())

    def test_failure_of_opinion_preserves_second_return_without_duplicate_launch(self):
        self.assertIn("SIDE_UNAVAILABLE",self._failed_cycles(fault=True))
        self.assertIn("SIDE_BLOCKED",self.go("next"))
        self.assertIn("CODEX_CALL_EXIT_1",self.go(*self.args,"diagnose","--attempt","2"))
        self.assertEqual(1,len((self.tmp/"calls.txt").read_text().splitlines()))
        self.assertIn("REVISION_REQUIRED",(self.work/"action-receipts.tsv").read_text())

    def test_stop_and_changed_decision_never_let_a_retry_through(self):
        self._failed_cycles()
        self.assertIn("SIDE_STOP",self._lead("stop","check support documentation"))
        self.assertIn("SIDE_STOP",self.go(*self.args,"reopen","--attempt","2","--reason","repeat",status=2))
        decision,=(self.repo/".git/wf001-actions").rglob("decision.tsv")
        decision.write_text(decision.read_text().replace("\tstop\t","\tchange\t"))
        self.assertIn("SIDE_BLOCKED",self.go("next"))


    def test_formal_rejections_only_run_diagnostic_on_live_resumption(self):
        self.script.with_name("research_providers.py").write_text(
            "def recovery_opinion(tags, *, challenge, reviewed):\n"
            "    return 'fixture','test-only','check assumptions before another attempt'\n")
        self._run_three_stages()
        self.go("reply", DEMO/"records/later.md","--round","1","--author","self")
        shutil.copyfile(TOOL.with_name("review_cycle.py"),self.script.with_name("review_cycle.py"))
        rec=self._review_records()
        args=("--records",rec,"--workspace",self.tmp,"--out",self.work)
        with (rec/"sources.tsv").open("a") as src:
            for i in (5,6):
                tag=f"s{i}"
                (self.tmp/(tag+".txt")).write_text(tag)
                src.write(f"{tag}\trecheck\t{tag}.txt\t{hashlib.sha256(tag.encode()).hexdigest()}\n")
        with (rec/"events.tsv").open("a") as events:
            for i,op,who,rev,source in [(7,"RETURN","lead","r2","s4"),(8,"CHANGE","eng","r3","s5"),
                                       (9,"SUBMIT","eng","r3","s5,s6"),(10,"RETURN","lead","r3","s6")]:
                events.write(f"E{i}\tI1\t2026-01-{i:02d}T10:00:00+08:00\t{op}\t{who}\t{rev}\t装夹\t{source}\t复验\n")
        self.assertIn("SIDE_REQUIRED",self.go("join",*args))
        self.assertIn("SIDE_REQUIRED",self.go("next",*args))
        entry=self._ticket()
        self.assertEqual("2",entry["failures"])
        self.assertFalse((self.tmp/"run-side").exists())
        attempt=self.go("claim",*args,"--key",entry["action"],"--owner","B 窗口",
                        "--state","claim",status=2)
        self.assertIn("SIDE_WAIT",attempt)
        self.assertFalse((self.work/"action-history.tsv").exists())
        self.assertIn("SIDE_WAIT",self.go("next",*args))


    def test_join_and_next_use_the_same_review_and_acceptance_revision(self):
        self._run_three_stages()
        shutil.copyfile(ROOT/"framework/tools/review_cycle.py",self.script.with_name("review_cycle.py"))
        rec=self._review_records()
        args=("--records",rec,"--workspace",self.tmp,"--out",self.work)
        def issue_key(verb):
            out=self.go(verb,*args)
            return next(line.split()[1] for line in out.splitlines() if " I2 REDESIGN " in line)
        key=issue_key("join")
        self.assertEqual(key,issue_key("next"))
        rx=self.go("claim",*args,"--key",key,"--owner","unrelated","--state","claim",status=2)
        self.assertIn("WRONG_OWNER",rx)
        table=rec/"issues.tsv"
        table.write_text(table.read_text().replace("独立复审签认","独立复审签认及尺寸复核"))
        self.assertNotEqual(key,issue_key("next"))
        self.go("claim",*args,"--key",key,"--owner","B 窗口","--state","claim",status=2)



if __name__ == "__main__":
    unittest.main()
