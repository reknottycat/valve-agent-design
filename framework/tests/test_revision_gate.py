"""Revision gates of the correction loop. Temporary directories only, no external path."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import review_cycle as rc
import revision_gate as rg


PEOPLE = ("id\tname\trole\n"
          "lead\t主线技术复核\tlead\n"
          "eng\tB 窗口工艺\tengineer\n"
          "rev\t内部交叉预查\treviewer\n"
          "app\t技术部批准\tapprover\n")
ISSUES = ("id\ttitle\tlevel\ttask\treturnTo\towner\tcause\timpact\tbefore\t"
          "blocker\tnext\taccept\n"
          "I1\t左端第 8 孔干涉\tP0\tJ\tD\tB 工艺\t同一根因\t装夹,余料\t旧值\t"
          "缺同版实测\t按原问题号改版\t独立复审签认\n")
TASKS = ("id\ttitle\towner\tstatus\twork\tinputs\toutputs\tblocker\tnext\t"
         "recipient\taccept\tupdated\tdepends\tlinks\n"
         "J\t汇合\t主线 · 研发协调\t待审\t汇合\t原件\t记录\t缺实测\t按原问题号答复\t"
         "独立工程师\t签认\t2026-01-05T10:00:00+08:00\t-\t-\n")
HEAD = "id\tissue\twhen\taction\tactor\trevision\timpact\tevidence\tsummary\n"


def event(eid, when, action, actor, revision, evidence, summary="记录"):
    return (f"{eid}\tI1\t{when}\t{action}\t{actor}\t{revision}\t装夹,余料\t"
            f"{evidence}\t{summary}\n")


BASE = (HEAD
        + event("E1", "2026-01-01T10:00:00+08:00", "FOUND", "lead", "r1", "s1", "发现")
        + event("E2", "2026-01-02T10:00:00+08:00", "RETURN", "lead", "r1", "s2", "退回")
        + event("E3", "2026-01-03T10:00:00+08:00", "CHANGE", "eng", "r2", "s3", "改版")
        + event("E4", "2026-01-04T10:00:00+08:00", "SUBMIT", "eng", "r2", "s3,s4,s2", "交回"))
WITHOUT = BASE.replace("s3,s4,s2", "s3,s4")


class GateTests(unittest.TestCase):
    """The revision gates of plan line 37. Read-only; nothing is dispatched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.records = self.root / "records"
        self.records.mkdir()
        for key in ("s1", "s2", "s3", "s4", "s5", "s6"):
            (self.root / (key + ".txt")).write_text(key, encoding="utf-8")

    def candidate(self, revision="r2", cid="s3", stage="RAW_MATERIAL",
                  counterexample="s2", affected="装夹,余料", path=None, sha=None,
                  released="2026-01-03T09:00:00+08:00"):
        if path is None:
            path = cid + ".txt"
        if sha is None:
            sha = rc.digest(self.root / path)
        return "\t".join(["I1", revision, cid, stage, counterexample, affected,
                           path, sha, released])

    def write(self, events=None, candidates=None, gates=None):
        (self.records / "people.tsv").write_text(PEOPLE, encoding="utf-8")
        (self.records / "issues.tsv").write_text(ISSUES, encoding="utf-8")
        (self.records / "tasks.tsv").write_text(TASKS, encoding="utf-8")
        rows = "id\tlabel\tpath\tsha256\n"
        for key in ("s1", "s2", "s3", "s4", "s5", "s6"):
            rows += (key + "\t原件 " + key + "\t" + key + ".txt\t"
                     + rc.digest(self.root / (key + ".txt")) + "\n")
        (self.records / "sources.tsv").write_text(rows, encoding="utf-8")
        (self.records / "events.tsv").write_text(BASE if events is None else events,
                                                 encoding="utf-8")
        for name, body in (("candidates.tsv", candidates), ("gates.tsv", gates)):
            path = self.records / name
            if path.exists():
                path.unlink()
            if body is None:
                continue
            if name == "candidates.tsv":
                head = ("issue\trevision\tcandidate_id\tstage\tcounterexample\t"
                        "affected\tpath\tsha256\treleased_at\n")
            else:
                head = "id\tgate\n"
            path.write_text(head + "".join(row + "\n" for row in body), encoding="utf-8")

    def states(self):
        return rc.issue_states(self.records, self.root)[1]

    def test_submit_without_the_original_counterexample_is_flagged(self):
        self.write(events=WITHOUT, candidates=[self.candidate()])
        step = self.states()["I1"]
        self.assertIn("COUNTEREXAMPLE_NOT_RERUN", step["flags"])
        self.assertEqual(step["state"], "WAIT_REVIEW")

    def test_a_declared_hard_gate_raises_on_the_same_ledger(self):
        self.write(events=WITHOUT, candidates=[self.candidate()],
                   gates=["G1\tCOUNTEREXAMPLE_NOT_RERUN"])
        findings, hard = rg.audit(self.records, self.root)
        with self.assertRaisesRegex(ValueError, "COUNTEREXAMPLE_NOT_RERUN"):
            rc.gate_check(findings["I1"], hard)
        step = self.states()["I1"]
        self.assertEqual((step["state"], step["dispatch"]), ("BLOCKED", "NO"))
        self.assertIn("COUNTEREXAMPLE_NOT_RERUN", step["resume_if"])

    def test_a_rationale_opened_before_the_material_is_flagged(self):
        self.write(candidates=[self.candidate(),
                               self.candidate(cid="s4", stage="DESIGN_RATIONALE",
                                              counterexample="-",
                                              released="2026-01-02T09:00:00+08:00")])
        step = self.states()["I1"]
        self.assertIn("RATIONALE_BEFORE_MATERIAL", step["flags"])

    def test_a_rejection_without_the_falsifier_is_flagged(self):
        events = BASE + event("E5", "2026-01-05T10:00:00+08:00", "REJECT", "rev", "r2",
                              "s5", "仍不通过")
        self.write(events=events, candidates=[self.candidate()])
        step = self.states()["I1"]
        self.assertIn("REJECT_WITHOUT_FALSIFIER", step["flags"])

    def test_a_candidate_of_another_revision_is_flagged(self):
        self.write(candidates=[self.candidate(revision="r9")])
        step = self.states()["I1"]
        self.assertIn("CANDIDATE_REVISION_MISMATCH", step["flags"])

    def test_a_candidate_whose_bytes_moved_is_flagged(self):
        self.write(candidates=[self.candidate(sha="0" * 64)])
        step = self.states()["I1"]
        self.assertIn("CANDIDATE_DIGEST_MISMATCH", step["flags"])

    def test_a_change_without_a_registered_candidate_is_flagged(self):
        self.write(candidates=[self.candidate(cid="s6")])
        step = self.states()["I1"]
        self.assertIn("CANDIDATE_NOT_REGISTERED", step["flags"])

    def test_a_ledger_without_the_candidate_table_replays_as_before(self):
        self.write()
        step = self.states()["I1"]
        self.assertEqual(step["state"], "WAIT_REVIEW")
        self.assertEqual(step["dispatch"], "NO")
        self.assertEqual(step["flags"], "-")
        self.assertNotIn("candidates.tsv", [p.name for p in self.records.iterdir()])

    def test_a_missing_candidate_table_cannot_downgrade_hard_gates(self):
        self.write(gates=["G1\tCOUNTEREXAMPLE_NOT_RERUN"])
        with self.assertRaisesRegex(ValueError, "hard gates require candidates"):
            self.states()
        with self.assertRaisesRegex(ValueError, "hard gates require candidates"):
            rg.audit(self.records, self.root)

    def test_a_closed_review_is_not_a_release(self):
        events = (BASE
                  + event("E5", "2026-01-05T10:00:00+08:00", "ACCEPT", "rev", "r2", "s5", "通过复核")
                  + event("E6", "2026-01-06T10:00:00+08:00", "CLOSE", "app", "r2", "s6", "批准"))
        self.write(events=events)
        step = self.states()["I1"]
        # A valid log alone no longer authenticates the local signers.
        self.assertEqual(step["state"], "BLOCKED")
        self.assertIn("UNVERIFIED_ORIGIN", step["flags"])
        self.assertEqual(step["dispatch"], "NO")
        self.assertIn("NO_TRANSFER", step["flags"])
        view = rg.engineering_view(step["state"])
        self.assertEqual(view["physical_release"], "NO_TRANSFER")
        self.assertEqual(view["engineering_signoff"], "NOT_ESTABLISHED")

    def test_the_command_counts_the_findings_and_the_issues_separately(self):
        import io
        import contextlib
        self.write(events=WITHOUT,
                   candidates=[self.candidate(),
                               self.candidate(cid="s4", stage="DESIGN_RATIONALE",
                                              counterexample="-",
                                              released="2026-01-02T09:00:00+08:00")])
        findings, _hard = rg.audit(self.records, self.root)
        self.assertEqual(len(findings["I1"]), 2)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = rg.main([str(self.records), "--workspace", str(self.root)])
        self.assertEqual(code, 0)
        line = [row for row in buffer.getvalue().splitlines()
                if row.startswith("REVISION_GATES")][0]
        parts = line.split()
        self.assertEqual(parts[parts.index("REVISION_GATES") + 1], "2")
        self.assertEqual(parts[parts.index("ISSUES") + 1], "1")

    def test_the_audit_reports_the_same_findings(self):
        self.write(events=WITHOUT, candidates=[self.candidate()])
        findings, hard = rg.audit(self.records, self.root)
        self.assertEqual([item["gate"] for item in findings["I1"]],
                         ["COUNTEREXAMPLE_NOT_RERUN"])
        self.assertEqual(hard, set())

    def test_wrong_path_missing_workspace_or_redirect_never_prove_original(self):
        pin = rc.digest(self.root / "s3.txt")
        self.write(candidates=[self.candidate(path="missing.txt", sha=pin)],
                   gates=["G1\tCANDIDATE_DIGEST_MISMATCH"])
        self.assertEqual(self.states()["I1"]["state"], "BLOCKED")
        self.write(candidates=[self.candidate()])
        _, state = rc.issue_states(self.records)
        self.assertEqual(state["I1"]["dispatch"], "NO")
        self.assertIn("UNVERIFIED_WORKSPACE", state["I1"]["flags"])
        with tempfile.TemporaryDirectory() as outside:
            late = Path(outside) / "copy.txt"
            (self.root / "s3.txt").rename(late)
            (self.root / "s3.txt").symlink_to(late)
            self.assertEqual(self.states()["I1"]["state"], "BLOCKED")
            self.assertIn("CANDIDATE_DIGEST_MISMATCH", self.states()["I1"]["flags"])

    def test_counterexample_cannot_be_replaced_by_a_generic_or_other_version_reference(self):
        events = BASE.replace("s3,s4,s2", "s3,s4,s1")
        self.write(events=events, candidates=[self.candidate(),
                   self.candidate(cid="s5", revision="r3", counterexample="s1")],
                   gates=["G1\tCOUNTEREXAMPLE_NOT_RERUN"])
        self.assertIn("COUNTEREXAMPLE_NOT_RERUN", self.states()["I1"]["flags"])
        self.assertEqual(self.states()["I1"]["state"], "BLOCKED")

    def test_only_the_actual_candidate_and_a_separate_fresh_check_count(self):
        events = BASE.replace("s3\t改版", "s3,s5\t改版")
        cases = [(events.replace("s3,s4,s2", "s5,s4,s2"), [self.candidate()],
                  "CANDIDATE_NOT_REGISTERED"),
                 (BASE, [self.candidate(), self.candidate(cid="s4", stage="DESIGN_RATIONALE",
                         released="2026-01-04T08:00:00+08:00")], "COUNTEREXAMPLE_NOT_RERUN")]
        for events, candidates, gate in cases:
            with self.subTest(gate=gate):
                self.write(events=events, candidates=candidates, gates=["G1\t" + gate])
                self.assertEqual(self.states()["I1"]["state"], "BLOCKED")

    def test_rationale_needs_all_materials_of_this_revision_first(self):
        for revision, timestamp, gate in (
                ("r3", "2026-01-04T09:00:00+08:00", "CANDIDATE_NOT_REGISTERED"),
                ("r2", "2026-01-03T09:00:00+08:00", "RATIONALE_BEFORE_MATERIAL"),
                ("r2", "2026-01-03T10:00:00+08:00", "RATIONALE_BEFORE_MATERIAL")):
            with self.subTest(revision=revision, timestamp=timestamp):
                self.write(candidates=[self.candidate(),
                         self.candidate(cid="s5", released="2026-01-03T11:00:00+08:00"),
                         self.candidate(cid="s6", revision=revision, stage="DESIGN_RATIONALE",
                                        counterexample="-", released=timestamp)],
                           gates=["G1\t" + gate])
                self.assertEqual(self.states()["I1"]["state"], "BLOCKED")

    def test_hard_violation_does_not_block_an_unrelated_issue(self):
        self.write(events=WITHOUT, candidates=[self.candidate()],
                   gates=["G1\tCOUNTEREXAMPLE_NOT_RERUN"])
        second = ISSUES.splitlines()[1].replace("I1", "I2")
        (self.records / "issues.tsv").write_text(ISSUES + second + "\n", encoding="utf-8")
        second_events = "".join(line.replace("I1", "I2").replace("E", "D", 1) + "\n"
                                for line in BASE.splitlines()[1:3])
        (self.records / "events.tsv").write_text(WITHOUT + second_events, encoding="utf-8")
        states = self.states()
        self.assertEqual(states["I1"]["state"], "BLOCKED")
        self.assertEqual(states["I2"]["dispatch"], "YES")

    def test_exact_registration_passes_with_no_review_or_release_claim(self):
        self.write(candidates=[self.candidate(),
                   self.candidate(cid="s6", stage="DESIGN_RATIONALE",
                                  released="2026-01-05T10:00:00+08:00", counterexample="-")],
                   gates=["G1\t" + ",".join(rc.GATE_NAMES)])
        step = self.states()["I1"]
        self.assertEqual((step["state"], step["flags"], step["dispatch"]),
                         ("WAIT_REVIEW", "-", "NO"))

    def test_author_rationale_cannot_double_as_raw_material_or_independent_report(self):
        events = (BASE
                  + event("E5", "2026-01-05T10:00:00+08:00", "ACCEPT", "rev", "r2", "s5")
                  + event("E6", "2026-01-06T10:00:00+08:00", "CLOSE", "app", "r2", "s6"))
        for cid in ("s3", "s5", "s6"):
            with self.subTest(cid=cid):
                rationale = self.candidate(cid=cid, stage="DESIGN_RATIONALE", counterexample="-",
                                            released="2026-01-03T13:00:00+08:00")
                self.write(events, [self.candidate(), rationale], ["G1\tRATIONALE_BEFORE_MATERIAL"])
                self.assertEqual(self.states()["I1"]["state"], "BLOCKED")
