import contextlib
import csv
import io
from pathlib import Path
import subprocess
import sys
import unittest

import coverage_gate as gate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "framework/tests"))
import test_execution_evidence as origins
from test_review_board import BoardFixture, rb, rc, tsv


class CoverageGateTests(BoardFixture):
    def write_rows(self, name, fields, rows):
        (self.records / name).write_text(
            tsv(fields, [tuple(row[field] for field in fields.split()) for row in rows]),
            encoding="utf-8",
        )

    def run_cli(self, *arguments):
        return subprocess.run([sys.executable, "-B", str(Path(gate.__file__)), *map(str, arguments)],
                              capture_output=True, text=True, check=False)

    def make_plan(self, name="plan.tsv"):
        plan = self.root / name
        result = self.run_cli("freeze", self.records, "--out", plan)
        self.assertEqual(result.returncode, 0, result.stderr)
        digest = rc.digest(plan)
        self.assertIn(digest, result.stdout)
        return plan, digest

    def score(self, plan, digest, name="coverage"):
        out = self.root / name
        result = self.run_cli("score", self.records, "--workspace", self.root, "--plan", plan,
                              "--expect-sha", digest, "--out", out)
        return result, out

    def test_zero_coverage_uses_the_entire_denominator_and_reports_p0_hold(self):
        tasks = list(rc.table(self.records / "tasks.tsv", rc.TASKS).values())
        history = list(rc.table(self.records / "task-history.tsv", rb.HISTORY).values())
        for i in range(2, 7):
            code = f"T{i}"
            tasks.append(dict(tasks[0], id=code, depends="T1"))
            history.append(dict(history[0], id=f"H{i}", task=code))
        self.write_rows("tasks.tsv", rc.TASKS, tasks)
        self.write_rows("task-history.tsv", rb.HISTORY, history)
        plan, digest = self.make_plan()
        result, out = self.score(plan, digest)
        self.assertEqual(result.returncode, 2, result.stderr)
        report = (out / "report.md").read_text(encoding="utf-8")
        for value in ("0/6", "至少需要 5 项", "ER-A", "主控 HOLD 1 项", "NO_TRANSFER", "事后冻结"):
            self.assertIn(value, report)
        with (out / "per_task.tsv").open(encoding="utf-8", newline="") as stream:
            outcomes = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual(len(outcomes), 6)
        self.assertEqual(outcomes[-1]["unverified_dependencies"], "T1")
        self.assertEqual(set(row["counted"] for row in outcomes), {"NO"})
        repeated, _ = self.score(plan, digest)
        self.assertEqual(repeated.returncode, 1)
        self.assertEqual((out / "report.md").read_text(encoding="utf-8"), report)
        self.assertEqual(self.run_cli("freeze", self.records, "--out", plan).returncode, 1)
        self.assertEqual(rc.digest(plan), digest)

    def test_changed_plan_rejected_before_output(self):
        plan, digest = self.make_plan()
        with plan.open("a", encoding="utf-8") as stream:
            stream.write("\n")
        result, out = self.score(plan, digest)
        self.assertEqual(result.returncode, 1)
        self.assertIn("SHA-256", result.stderr)
        self.assertFalse(out.exists())

    def test_changed_acceptance_or_removed_task_rejected(self):
        plan, digest = self.make_plan()
        task, = rc.table(self.records / "tasks.tsv", rc.TASKS).values()
        self.write_rows("tasks.tsv", rc.TASKS, [dict(task, accept="仅查文件名即可通过")])
        result, out = self.score(plan, digest)
        self.assertEqual(result.returncode, 1)
        self.assertIn("task/T1/accept", result.stderr)
        self.assertFalse(out.exists())
        self.write_rows("tasks.tsv", rc.TASKS, [task, dict(task, id="T2")])
        larger_plan, larger_digest = self.make_plan("larger.tsv")
        self.write_rows("tasks.tsv", rc.TASKS, [task])
        result, out = self.score(larger_plan, larger_digest)
        self.assertEqual(result.returncode, 1)
        self.assertIn("任务分母变化", result.stderr)
        self.assertFalse(out.exists())

    def test_existing_issue_scope_retained_and_new_issue_allowed(self):
        plan, digest = self.make_plan()
        issue, = rc.table(self.records / "issues.tsv", rc.ISSUES).values()
        self.write_rows("issues.tsv", rc.ISSUES, [])
        result, out = self.score(plan, digest)
        self.assertEqual(result.returncode, 1)
        self.assertIn("issue/ER-A/", result.stderr)
        self.assertFalse(out.exists())
        self.write_rows("issues.tsv", rc.ISSUES, [issue, dict(issue, id="ER-B")])
        events = list(rc.table(self.records / "events.tsv", rc.EVENTS).values())
        self.write_rows("events.tsv", rc.EVENTS, [*events, dict(events[0], id="E3", issue="ER-B")])
        result, out = self.score(plan, digest)
        self.assertEqual(result.returncode, 2, result.stderr)
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn("未通过的 P0 问题 2 项", report)
        self.assertIn("ER-B", report)

    @unittest.skipUnless(Path("/usr/bin/ssh-keygen").is_file(), "needs isolated test signers")
    def test_actual_origin_verification_then_new_evidence_drift(self):
        case = origins.Origins("test_verified_origin_then_changed_log")
        self.addCleanup(case.doCleanups)
        case.setUp()
        plan = case.root / "plan.tsv"
        cli = ("score", str(case.records), "--workspace", str(case.root), "--plan", str(plan))
        with contextlib.redirect_stdout(io.StringIO()):
            gate.freeze(case.records, plan)
            args = (*cli, "--expect-sha", rc.digest(plan))
            case.plan()
            case.run_check()
            pending = case.root / "pending"
            self.assertEqual(gate.main([*args, "--out", str(pending)]), 2)
            case.sign("review", "P2")
            verified = case.root / "verified"
            self.assertEqual(gate.main([*args, "--out", str(verified)]), 0)
            (case.folder / "run.stderr").write_text("changed evidence", encoding="utf-8")
            drift = case.root / "drift"
            self.assertEqual(gate.main([*args, "--out", str(drift)]), 2)
        report = (verified / "report.md").read_text(encoding="utf-8")
        self.assertIn("1/1 = 100.00%", report)
        self.assertIn("主控 HOLD 1 项", report)
        self.assertIn("NO_TRANSFER", report)
        self.assertIn("0/1 = 0.00%", (drift / "report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
