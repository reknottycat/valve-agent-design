
"""The board projection must keep its declared types. One name, one meaning."""

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework/tools"))
import review_board as rb
import review_cycle as rc

TAB = chr(9)
NEW = chr(10)
NOW = datetime(2026, 1, 3, 0, 0, tzinfo=rb.ZONE)


def tsv(header, rows):
    return NEW.join([TAB.join(header.split())] + [TAB.join(row) for row in rows]) + NEW


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class BoardFixture(unittest.TestCase):
    """One review ledger, one workspace, one frozen control table."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.records = self.root / "review"
        self.records.mkdir()
        self.write("orig.md", "原位实测记录：退刀段仍切削。")
        self.write("ledger.md", "项目台账 PRJ 构型 D03。")
        self.write("verdict.txt", "UNRESOLVED ER-A" + NEW + "FORMAL_REVIEW_ONLY" + NEW)
        self.write("control.tsv", tsv("task status transfer", [("T1", "HOLD", "NO_TRANSFER")]))
        sources = [("orig", "原件", "orig.md", sha((self.root / "orig.md").read_text())),
                   ("ledger", "项目台账", "ledger.md", sha((self.root / "ledger.md").read_text())),
                   ("control", "冻结表", "control.tsv", sha((self.root / "control.tsv").read_text())),
                   ("verdict", "汇合回执", "verdict.txt", sha((self.root / "verdict.txt").read_text()))]
        (self.records / "sources.tsv").write_text(tsv(rb.SOURCES, sources), encoding="utf-8")
        (self.records / "overview.tsv").write_text(tsv(rb.CONFIG, [
            ("PRJ", "DN200", "D03", "研发复审", "复审进行中", "按问题号改版", "禁止传值",
             "T1", "orig,ledger,control,verdict", "ledger", "control", "verdict")]), encoding="utf-8")
        (self.records / "standards.tsv").write_text(tsv(rc.NORMS, [
            ("S1", "GB/T 1", "2020", "https://example.com/a", "1.1", "2026-01-01", "-", "-",
             "CURRENT", "OFFICIAL_LIST", "CONTEXT", "IN_SCOPE", "-", "对照", "只作对照"),
            ("S2", "JB/T 2", "2021", "https://example.com/b", "2.1", "2026-01-01", "-", "-",
             "CURRENT", "READ", "CANDIDATE", "IN_SCOPE", "受控副本", "刀轴", "选型")]), encoding="utf-8")
        (self.records / "tasks.tsv").write_text(tsv(rc.TASKS, [
            ("T1", "刀具复核", "周工", "在做", "复核", "orig.md", "改版", "缺实测", "改版",
             "吴工", "签认", "2026-01-02T00:00:00+08:00", "-", "orig")]), encoding="utf-8")
        (self.records / "task-history.tsv").write_text(tsv(rb.HISTORY, [
            ("H1", "T1", "2026-01-02T00:00:00+08:00", "林工", "D03", "在做", "orig", "已派")]),
            encoding="utf-8")
        (self.records / "people.tsv").write_text(tsv(rc.PEOPLE, [
            ("P1", "林工", "lead"), ("P2", "吴工", "reviewer"), ("P3", "周工", "engineer")]),
            encoding="utf-8")
        (self.records / "issues.tsv").write_text(tsv(rc.ISSUES, [
            ("ER-A", "刀具总成", "P0", "T1", "T1", "周工", "退刀仍切削", "刀轴,装夹", "原值",
             "缺同版实测", "按原问题号改版", "独立复审签认")]), encoding="utf-8")
        (self.records / "events.tsv").write_text(tsv(rc.EVENTS, [
            ("E1", "ER-A", "2026-01-02T01:00:00+08:00", "FOUND", "P1", "D03", "刀轴", "orig",
             "发现退刀仍切削"),
            ("E2", "ER-A", "2026-01-02T02:00:00+08:00", "RETURN", "P1", "D03", "刀轴", "orig",
             "证据不足退回")]), encoding="utf-8")
        self.entry = self.root / "board.html"

    def write(self, name, text):
        (self.root / name).write_text(text, encoding="utf-8")

    def report(self):
        return rb.assemble(self.root, self.records, self.entry, NOW)

    def prepare_task_pass(self):
        """An independently reviewed proof tied to the pre-existing task criterion."""
        criteria = "同版运行结果满足刀具包络、工序及检验条件"
        task = dict(zip(rc.TASKS.split(), (
            "T1", "刀具复核", "周工", "通过", "复核", "orig.md", "改版", "-", "改版",
            "吴工", criteria, "2026-01-02T03:00:00+08:00", "-", "orig,basis")))
        overview = next(iter(rc.table(self.records/"overview.tsv", rb.CONFIG).values()))
        overview["revision"] = "PROJECT-R07"
        (self.records/"overview.tsv").write_text(tsv(rb.CONFIG, [tuple(overview[k] for k in rb.CONFIG.split())]), encoding="utf-8")
        requirements_sha = rb.task_requirements_digest("PRJ", "PROJECT-R07", task)
        input_sha = sha((self.root/"orig.md").read_text(encoding="utf-8"))
        artifact = "本版刀具总成路径计算结果，检查项均在约束内。"
        artifact_sha = sha(artifact)
        basis = "原始任务验收条件\n" + criteria + "\n"
        basis_sha = sha(basis)
        execution = ("TASK_PROOF_EXECUTION PASS\nTASK T1\nPROJECT PRJ\nPROJECT_REVISION PROJECT-R07\n" +
                     "TASK_REQUIREMENTS_SHA " + requirements_sha + "\nREVISION D03\nINPUT orig\nINPUT_SHA " +
                     input_sha + "\nARTIFACT result\nARTIFACT_SHA " + artifact_sha + "\nEXECUTOR P3\n")
        execution_sha = sha(execution)
        review = ("TASK_PROOF_REVIEW PASS\nTASK T1\nPROJECT PRJ\nPROJECT_REVISION PROJECT-R07\n" +
                  "TASK_REQUIREMENTS_SHA " + requirements_sha + "\nREVISION D03\nEVENT H2\nINPUT orig\nINPUT_SHA " +
                  input_sha + "\nEXECUTION exec\nEXECUTION_SHA " + execution_sha +
                  "\nARTIFACT result\nARTIFACT_SHA " + artifact_sha + "\nBASIS basis\nBASIS_SHA " +
                  basis_sha + "\nREVIEWER P2\nCRITERIA " + criteria + "\n")
        files = {"exec": ("execution.txt", execution), "result": ("result.txt", artifact),
                 "review": ("review.txt", review), "basis": ("basis.txt", basis)}
        records = rc.table(self.records/"sources.tsv", rb.SOURCES)
        evidence = ["orig"]
        for source_id, (name, body) in files.items():
            path = self.root/name
            path.write_text(body, encoding="utf-8")
            records[source_id] = dict(id=source_id, label=name, path=name, sha256=sha(body))
            evidence.append(source_id)
        (self.records/"sources.tsv").write_text(tsv(rb.SOURCES, [
            tuple(row[k] for k in rb.SOURCES.split()) for row in records.values()]), encoding="utf-8")
        (self.records/"tasks.tsv").write_text(tsv(rc.TASKS, [tuple(task[k] for k in rc.TASKS.split())]), encoding="utf-8")
        event = ("H2", "T1", "2026-01-02T03:00:00+08:00", "吴工", "D03", "通过",
                 ",".join(evidence), "依据原条件独立复核通过")
        (self.records/"task-history.tsv").write_text(tsv(rb.HISTORY, [event]), encoding="utf-8")
        proof = ("T1", "H2", "D03", "orig", "exec", "result", "review", "P3", "P2", "PASS", "basis", criteria)
        (self.records/"task-proof.tsv").write_text(tsv(rb.TASK_PROOF, [proof]), encoding="utf-8")
        # This task proof fixture has no separately associated ER issue.
        (self.records/"issues.tsv").write_text(tsv(rc.ISSUES, []), encoding="utf-8")
        (self.records/"events.tsv").write_text(tsv(rc.EVENTS, []), encoding="utf-8")


class ReceiptTests(BoardFixture):
    def test_blocked_or_historical_attempt_is_not_a_new_dispatch(self):
        import next_action as na
        work = self.root / "work"
        work.mkdir()
        key = "ER-A-0123456789ab"
        def time(hour):
            return f"2026-01-02T{hour:02d}:00:00+08:00"
        self.write("new.md", "新版")
        self.write("dispatch.md", "派发 " + key + "#2")
        self.write("ack.md", "接单 " + key + "#2")
        refs=na.evidence_refs(self.root/"dispatch.md",self.root/"ack.md",key,"2")
        ledger, row, _ = na.claim({},key,"周工",time(3),"1"*64)
        history = [row]
        ledger, row, _ = na.failed(ledger,key,"周工","失败",time(4))
        history.append(row)
        ledger, row, _ = na.reopen(ledger,key,"周工",time(5),"取得新证据")
        history.append(row)
        ledger, row, _ = na.dispatch(ledger,key,"周工",*refs,"1"*64,time(6))
        history.append(row)
        ledger, row, _ = na.returned(ledger,key,"周工",self.root/"new.md","观察",0,time(7))
        history.append(row)
        na.write_receipts(work/"action-receipts.tsv", ledger)
        (work/"action-history.tsv").write_text(tsv(" ".join(na.RECEIPTS), [
            [r[k] for k in na.RECEIPTS] for r in history]))
        def project():
            return rb.assemble(self.root, self.records, self.entry, NOW, work)
        report = project()
        self.assertEqual(report["attemptCount"], 2)
        item = report["issues"][0]
        self.assertEqual([a["state"] for a in item["attempts"]], ["FAILED","RETURNED"])
        self.assertNotIn("new.md", item["resumeEvidence"])  # no plan identity yet
        (work/"next-actions-state.tsv").write_text(tsv("key issue state dispatch flags owner", [
            (key, "ER-A", "REDESIGN", "NO", "-", "周工")]))
        action = dict(issue="ER-A", source_event="E2", input_sha="1"*64, owner="周工")
        na.write_actions(work/"next-actions.tsv", [action])
        item = project()["issues"][0]
        self.assertIn("new.md", item["resumeEvidence"])
        self.assertEqual(item["nextStep"]["dispatch"], "NO")
        self.assertEqual(item["status"], "退回")  # no engineering approval
        self.write("ack.md", "已被替换")
        self.assertNotIn("new.md", project()["issues"][0]["resumeEvidence"])
        self.write("ack.md", "接单 " + key + "#2")
        self.write("new.md", "已改")
        report = project()
        self.assertNotIn("new.md", report["issues"][0]["resumeEvidence"])
        self.assertTrue(report["alerts"])

    def test_repeat_failures_supersede_normal_retry_even_when_view_is_stale(self):
        import next_action as na
        from engineering_workflow import CRITERIA
        work = self.root / "work"
        work.mkdir()
        issues, states = rc.issue_states(self.records, self.root, NOW)
        events = rc.table(self.records / "events.tsv", rc.EVENTS).values()
        pins = {k: r["sha256"] for k, r in rc.table(self.records / "sources.tsv", rb.SOURCES).items()}
        states["ER-A"]["basis"] = na.review_basis(issues["ER-A"], events, pins)
        outcome = dict(decision="a"*64, input_sha="b"*64, criteria=CRITERIA, issues=states)
        plan, = na.plan_next(outcome, issues)
        key = plan["_key"]
        def when(h):
            return f"2026-01-02T{h:02d}:00:00+08:00"
        ledger, row, _ = na.claim({}, key, "周工", when(3), "b"*64)
        history = [row]
        for attempt in ("1", "2"):
            hour = 4 if attempt == "1" else 7
            if attempt == "2":
                ledger, row, _ = na.reopen(ledger, key, "周工", when(hour-1), "取得新证据")
                history.append(row)
            outgoing = work / ("dispatch" + attempt)
            incoming = work / ("ack" + attempt)
            outgoing.write_text("派发 " + key + "#" + attempt)
            incoming.write_text("接单 " + key + "#" + attempt)
            refs = na.evidence_refs(outgoing, incoming, key, attempt)
            ledger, row, _ = na.dispatch(ledger, key, "周工", *refs, "b"*64, when(hour))
            history.append(row)
            ledger, row, _ = na.failed(ledger, key, "周工", "失败", when(hour+1))
            history.append(row)
        na.write_views(work, history, ledger)
        def step():
            return rb.assemble(self.root, self.records, self.entry, NOW, work)["nextActions"][0]
        self.assertEqual(step()["dispatch"], "NO")
        plan["action"] = "复查退刀段"
        na.write_actions(work / "next-actions.tsv", [plan])
        for tag in rb.SIDE_ACTION:
            ready = tag == "SIDE_READY"
            (work / "next-actions-state.tsv").write_text(tsv("key issue state dispatch flags owner", [
                (key, "ER-A", "REDESIGN" if ready else tag, "YES" if ready else "NO", tag, "周工")]))
            action = step()
            self.assertEqual(action["dispatch"], "NO")
            self.assertIn(tag, action["flags"])
            self.assertIn("复查退刀段", action["action"])
        # Same event id, corrected evidence summary. Old views cannot permit a retry.
        path = self.records / "events.tsv"
        path.write_text(path.read_text().replace("证据不足退回", "更正退回原因"))
        action = step()
        self.assertEqual(action["dispatch"], "NO")
        self.assertNotIn("复查退刀段", action["action"])
        self.assertNotIn("SIDE_READY", action["flags"])

    def test_invalid_ledger_visible_on_board_and_prevents_silent_redispatch(self):
        self.write("action-receipts.tsv","invalid\n")
        report = rb.assemble(self.root, self.records, self.entry, NOW, self.root)
        self.assertTrue(report["alerts"])
        self.assertEqual(report["issues"][0]["nextStep"]["dispatch"], "NO")

    def test_enrolled_gate_requires_candidates(self):
        (self.records/"gates.tsv").write_text(tsv(rc.GATES,[("G1", rc.GATE_CANDIDATE_MISSING)]))
        with self.assertRaises(ValueError):
            self.report()


class CountTypeTests(BoardFixture):
    def test_candidate_count_is_a_number_and_not_the_lesson_list(self):
        report = self.report()
        self.assertIsInstance(report["candidateCount"], int)
        self.assertNotIsInstance(report["candidateCount"], bool)
        # One standard is a candidate; CONTEXT standards are not counted.
        self.assertEqual(report["candidateCount"], 1)
        self.assertEqual(report["sourceCount"], 2)
        self.assertIsInstance(report["lessonCandidates"], list)
        self.assertEqual(len(report["lessonCandidates"]), 1)

    def test_the_two_counts_do_not_share_a_variable(self):
        report = self.report()
        self.assertNotEqual(type(report["candidateCount"]), type(report["lessonCandidates"]))
        self.assertIsInstance(report["pendingCount"], int)
        self.assertIsInstance(report["holdCount"], int)
        self.assertIsInstance(report["attemptCount"], int)


class TaskPassTests(BoardFixture):
    def update_source_digest(self, source_id, path):
        sources = rc.table(self.records/"sources.tsv", rb.SOURCES)
        sources[source_id]["sha256"] = sha(path.read_text(encoding="utf-8"))
        (self.records/"sources.tsv").write_text(tsv(rb.SOURCES, [
            tuple(row[k] for k in rb.SOURCES.split()) for row in sources.values()]), encoding="utf-8")

    def update_task(self, **changes):
        task = next(iter(rc.table(self.records/"tasks.tsv", rc.TASKS).values()))
        task.update(changes)
        (self.records/"tasks.tsv").write_text(tsv(rc.TASKS, [
            tuple(task[k] for k in rc.TASKS.split())]), encoding="utf-8")

    def test_complete_but_self_authored_proof_is_pending(self):
        self.prepare_task_pass()
        task, = self.report()["tasks"]
        self.assertEqual(task["status"], "待审")
        self.assertIn("来源", task["evidenceStatus"])

    def test_declared_pass_without_proof_is_only_pending_review(self):
        rows = list(rc.table(self.records/"tasks.tsv", rc.TASKS).values())
        row = next(iter(rows))
        row["status"] = "通过"
        (self.records/"tasks.tsv").write_text(tsv(rc.TASKS, [tuple(row[k] for k in rc.TASKS.split())]), encoding="utf-8")
        history = (self.records/"task-history.tsv").read_text(encoding="utf-8").replace("在做", "通过")
        (self.records/"task-history.tsv").write_text(history, encoding="utf-8")
        task, = self.report()["tasks"]
        self.assertEqual(task["status"], "待审")
        self.assertIn("申报通过，尚未核验", task["blocker"])
        self.assertIn("缺逐任务", task["blocker"])

    def test_old_revision_or_reused_source_cannot_support_pass(self):
        self.prepare_task_pass()
        proof = self.records/"task-proof.tsv"
        good = proof.read_text(encoding="utf-8")
        proof.write_text(good.replace("\tD03\t", "\tD02\t", 1), encoding="utf-8")
        task, = self.report()["tasks"]
        self.assertEqual(task["status"], "待审")
        proof.write_text(good.replace("\texec\tresult\t", "\torig\tresult\t"), encoding="utf-8")
        task, = self.report()["tasks"]
        self.assertEqual(task["status"], "待审")

    def test_same_person_cannot_execute_and_review(self):
        self.prepare_task_pass()
        proof = self.records/"task-proof.tsv"
        proof.write_text(proof.read_text(encoding="utf-8").replace("\tP3\tP2\t", "\tP2\tP2\t"), encoding="utf-8")
        task, = self.report()["tasks"]
        self.assertEqual(task["status"], "待审")

    def test_conflicting_or_repeated_review_fields_are_rejected(self):
        for addition in ("TASK_PROOF_REVIEW FAIL ", "REVISION D02"):
            with self.subTest(addition=addition):
                self.setUp()
                self.prepare_task_pass()
                review = self.root/"review.txt"
                with review.open("a", encoding="utf-8") as stream:
                    stream.write(addition + "\n")
                self.update_source_digest("review", review)
                task, = self.report()["tasks"]
                self.assertNotEqual(task["status"], "通过")

    def test_project_revision_and_task_requirements_are_bound(self):
        cases = ({"outputs": "整套加工图和装机报告"}, {"work": "改为整机仿真"})
        for changes in cases:
            with self.subTest(changes=changes):
                self.setUp()
                self.prepare_task_pass()
                self.update_task(**changes)
                task, = self.report()["tasks"]
                self.assertNotEqual(task["status"], "通过")
        self.setUp()
        self.prepare_task_pass()
        overview = next(iter(rc.table(self.records/"overview.tsv", rb.CONFIG).values()))
        overview["revision"] = "PROJECT-R08"
        (self.records/"overview.tsv").write_text(tsv(rb.CONFIG, [
            tuple(overview[k] for k in rb.CONFIG.split())]), encoding="utf-8")
        task, = self.report()["tasks"]
        self.assertNotEqual(task["status"], "通过")

    def test_new_latest_event_cannot_reuse_old_review_event_binding(self):
        self.prepare_task_pass()
        history = self.records/"task-history.tsv"
        original = history.read_text(encoding="utf-8").splitlines()[1]
        newer = original.replace("H2\t", "H3\t", 1).replace("T03:", "T04:")
        history.write_text(history.read_text(encoding="utf-8") + newer + "\n", encoding="utf-8")
        self.update_task(updated="2026-01-02T04:00:00+08:00")
        proof = next(iter(rc.table(self.records/"task-proof.tsv", rb.TASK_PROOF, key="task").values()))
        proof["event"] = "H3"
        (self.records/"task-proof.tsv").write_text(tsv(rb.TASK_PROOF, [
            tuple(proof[k] for k in rb.TASK_PROOF.split())]), encoding="utf-8")
        task, = self.report()["tasks"]
        self.assertNotEqual(task["status"], "通过")


class SchemaTests(BoardFixture):
    """The projection has to satisfy its own schema."""

    def schema(self):
        return json.loads((ROOT / "framework/review/workbench.schema.json").read_text(encoding="utf-8"))

    def check(self, value, spec, defs, path):
        if "$ref" in spec:
            spec = defs[spec["$ref"].split("/")[-1]]
        kind = spec.get("type")
        if kind == "object":
            self.assertIsInstance(value, dict, path)
            properties = spec.get("properties", {})
            for name in spec.get("required", []):
                self.assertIn(name, value, path + "." + name)
            if spec.get("additionalProperties") is False:
                for name in value:
                    self.assertIn(name, properties, path + "." + name)
            for name, child in properties.items():
                if name in value:
                    self.check(value[name], child, defs, path + "." + name)
            return
        if kind == "array":
            self.assertIsInstance(value, list, path)
            for index, item in enumerate(value):
                self.check(item, spec.get("items", {}), defs, path + "[" + str(index) + "]")
            return
        if kind == "integer":
            self.assertIsInstance(value, int, path)
            self.assertNotIsInstance(value, bool, path)
            if "minimum" in spec:
                self.assertGreaterEqual(value, spec["minimum"], path)
            return
        if kind == "string":
            self.assertIsInstance(value, str, path)
            return
        if kind == "boolean":
            self.assertIsInstance(value, bool, path)
            return
        if "enum" in spec:
            self.assertIn(value, spec["enum"], path)

    def test_the_whole_projection_matches_the_schema(self):
        schema = self.schema()
        report = self.report()
        self.check(report, schema, schema["$defs"], "board")
        for issue in report["issues"]:
            self.check(issue, schema["$defs"]["issue"], schema["$defs"], "issue")

    def test_the_written_page_carries_the_same_types(self):
        out = self.root / "board.html"
        rb.write(self.report(), out, rb.ASSETS / "workbench.html")
        text = out.read_text(encoding="utf-8")
        start = text.index('<script type="application/json" id="board-data">')
        start = text.index(">", start) + 1
        payload = json.loads(text[start:text.index("</script>", start)])
        self.assertIsInstance(payload["candidateCount"], int)
        self.assertIsInstance(payload["lessonCandidates"], list)


if __name__ == "__main__":
    unittest.main()
