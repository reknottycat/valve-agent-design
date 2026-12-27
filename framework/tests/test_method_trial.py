"""Public synthetic fault injection only. No model, hidden task or signature."""
import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import method_trial as trial
import method_score as scoring
from method_trial import lessons, ledger

TASK = "LAB-E1-ENV-048"
ITERATION = "IT-LAB-20261228-01"


def sha(s):
    return lessons.digest(s.encode())


def save(path, data):
    raw = json.dumps(data, sort_keys=True)
    path.write_text(raw)
    return sha(raw)


def proposal(stage="synthetic", d=True):
    cases = {}
    for i in range(scoring.STAGES[stage][0]):
        cases[f"job{i}"] = dict(family=f"group{i%3}", kind="delivery", expected="PASS",
                                input_sha=sha(f"in{i}"), oracle_sha=sha(f"ok{i}"))
    for kind in sorted(scoring.CONTROLS):
        cases[kind] = dict(family="control", kind=kind,
                           expected="HOLD" if kind in ("stop", "counter") else "PASS",
                           input_sha=sha("in0" if kind == "repeat" else kind),
                           oracle_sha=sha("ok0" if kind in ("repeat", "reorder", "unrelated") else kind))
    return dict(problem="recurring evidence drift", prediction="more valid first attempts",
                rival="no difference", if_supported="review next stage", if_refuted="keep baseline",
                boundary="synthetic comparisons only", stop="any false release",
                rollback="restore baseline version", tools="fixture-v1", model="synthetic-1",
                branch="experiment/synthetic", workdir="isolated", follow_up="new work item after revision",
                evaluator_sha=sha("synthetic oracle"), environment_sha=sha("fixture env"),
                rules_sha=trial.rules_sha(), candidate_sha=sha("fixture change"), head="3"*40,
                task=TASK, stage=stage, mechanism="lesson-binding", pilot_task="LAB-E1-ENV-047" if stage == "replication" else "",
                roles={k: k for k in scoring.ROLES}, commit="1"*40, tree="2"*40, origins=[], trigger="repeat",
                budget=dict(tokens=0, elapsed_ms=5000, peak_bytes=10000, interventions=0,
                            batches=1, paid=0, reserve_bytes=100000, increment_bytes=100000),
                cases=cases, costs={a: dict.fromkeys(scoring.COST, 1 if a == "C" else 2)
                                    for a in ("ABCD" if d else "ABC")}, reuse=3,
                d_review=sha("synthetic D") if d else "", no_d="" if d else "no reviewed alternative")


def matrix(p, pin):
    rows = []
    for arm in p["costs"]:
        for name, case in p["cases"].items():
            for i in range(1, scoring.STAGES[p["stage"]][1]+1):
                rows.append(dict(arm=arm, case=name, attempt=i, input_sha=case["input_sha"],
                                 model=p["model"] if arm != "D" else "deterministic",
                                 result=case["expected"], output_sha=case["oracle_sha"],
                                 reviews=dict(reviewer1="YES", reviewer2="YES"),
                                 evidence_sha=sha(f"{arm}-{name}-{i}"), environment_sha=p["environment_sha"],
                                 evaluator_sha=p["evaluator_sha"], candidate_sha=p["candidate_sha"] if arm == "C"
                                 else p["d_review"] if arm == "D" else p["tree"],
                                 tokens=0, elapsed_ms=1, peak_bytes=1, interventions=0,
                                 **dict.fromkeys(scoring.RED, 0)))
    return dict(plan_sha=pin, roles=p["roles"], rows=rows, actual_costs=copy.deepcopy(p["costs"]))


def candidate(root, conn, suffix):
    """Use the real capture format from two synthetic failed business tasks."""
    tid = "LAB-E2-VER-" + suffix
    folder = root/tid
    case = folder/"case"
    case.mkdir(parents=True)
    (case/"main.md").write_text("known condition")
    rows = ["id\tkind\tneeds\tanchor\tclaim", "B\tbase\t-\tknown condition\tfixed",
            "R\trisk\tB\t-\tmissing", "L\tlink\tR\t-\tbound", "C\tcheck\tL\t-\tversion",
            "A\toption\tC\t-\tretry", "D\toption\tC\t-\tstop", "P\tpick\tA,D\t-\tstop"]
    (case/"first.tsv").write_text("\n".join(rows))
    (case/"later.md").write_text("changed version " + suffix)
    (case/"challenge.tsv").write_text("arm\tid\tanchor\tobjection\nmain\tC\tchanged version\tdrift")
    (case/"update.tsv").write_text("id\taction\tanchor\treason\nC\topen\tchanged version\tfailed")
    (case/"tasks.tsv").write_text("id\tcondition\tobservation\topposite\tdecision\nC\tchanged\tcheck\tstale\treopen")
    manifest = "".join(f"{lessons.digest(f.read_bytes())}  {f.name}\n" for f in sorted(case.iterdir()))
    (case/"update.sha256").write_text(manifest)
    (folder/"update.pin").write_text(sha(manifest))
    lessons.capture(folder)
    path = folder/"lessons.tsv"
    item = lessons.read(path)[0]
    ledger.create_task(conn, "LAB", ITERATION, tid, "synthetic failure", "VER", initial_state="READY")
    ledger.start_run(conn, tid, "FIXTURE", "offline")
    ledger.finish_run(conn, tid, tid+"#R1", "FAIL")
    digest = lessons.digest(path.read_bytes())
    ledger.link_artifact(conn, tid, tid+"#R1", "ART-"+suffix, f"{tid}/lessons.tsv", digest)
    return dict(run=tid+"#R1", file="lessons.tsv", sha256=digest, fingerprint=item["fingerprint"], node="C")


def register(root, conn, p):
    ledger.create_project(conn, "LAB")
    ledger.create_iteration(conn, "LAB", ITERATION)
    ledger.activate_iteration(conn, ITERATION)
    p["origins"] = [candidate(root, conn, key) for key in ("001", "002")]
    pin = save(root/"plan.json", p)
    ledger.create_task(conn, "LAB", ITERATION, TASK, "synthetic research", "ENV",
                       acceptance="method-v1:"+pin, initial_state="READY")
    return pin


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root/"test.sqlite"
        self.conn = ledger.connect(self.db)
        self.addCleanup(self.conn.close)
        self.p = proposal()
        self.pin = register(self.root, self.conn, self.p)

    def execute(self, action):
        return trial.execute(self.conn, self.root, action)

    def test_captured_lessons_to_report_never_promotes_synthetic(self):
        self.assertEqual(self.execute("reserve")["status"], "RESERVED")
        r = matrix(self.p, self.pin)
        save(self.root/"receipt.json", r)
        before = self.execute("finish")
        self.assertEqual(before["reasons"], ["SYNTHETIC_ONLY"])
        self.assertEqual(before["action"], "KEEP_BASELINE")
        self.assertEqual(before, self.execute("review"))
        decision = dict(action="accept", pr=1, head=self.p["head"], receipt_sha=before["receipt_sha"],
                        reason="claimed", follow_up_task="LAB-E2-VER-003", rollback=self.p["rollback"])
        save(self.root/"decision.json", decision)
        with self.assertRaisesRegex(ValueError, "ADOPTION_BLOCKED"):
            self.execute("decision")
        r["rows"][0]["result"] = "FAIL"
        save(self.root/"receipt.json", r)
        with self.assertRaisesRegex(ValueError, "UNBOUND_RESULT"):
            self.execute("review")

    def test_reservation_is_atomic_and_interruption_counts(self):
        def reserve(_):
            with closing(ledger.connect(self.db)) as conn:
                try:
                    return trial.execute(conn, self.root, "reserve")["status"]
                except ValueError:
                    return "DENIED"
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(reserve, range(2)), ["RESERVED", "DENIED"])
        self.assertEqual(self.execute("interrupt")["status"], "INTERRUPTED")
        ledger.set_task_state(self.conn, TASK, "READY")
        with self.assertRaisesRegex(ValueError, "SPENT"):
            self.execute("reserve")

    def test_disk_and_drift_fail_before_reservation(self):
        with patch.object(trial.shutil, "disk_usage") as disk:
            disk.return_value.free = 1
            with self.assertRaisesRegex(ValueError, "DISK_RESERVE"):
                self.execute("reserve")
        self.p["budget"]["tokens"] += 1
        save(self.root/"plan.json", self.p)
        with self.assertRaisesRegex(ValueError, "NOT_FROZEN"):
            self.execute("reserve")
        self.assertFalse(any(e["event_type"] == "RUN_STARTED" for e in ledger.load_events(self.conn, task_id=TASK)))

    def test_source_drift_and_symlink(self):
        path = self.root/"LAB-E2-VER-001"/"lessons.tsv"
        path.write_text("drift")
        with self.assertRaisesRegex(ValueError, "SOURCE_DRIFT"):
            self.execute("reserve")
        path.rename(path.with_suffix(".old"))
        path.symlink_to(self.root/"plan.json")
        with self.assertRaisesRegex(ValueError, "UNSAFE_INPUT"):
            self.execute("reserve")

    def test_duplicate_origin_and_single_unconfirmed(self):
        tasks = {t["task_id"]: t for t in ledger.project(self.conn)["tasks"]}
        self.p["origins"][1] = self.p["origins"][0]
        with self.assertRaisesRegex(ValueError, "DUPLICATE_ORIGIN"):
            trial.signal(self.root, tasks, self.p)
        self.p["origins"].pop()
        with self.assertRaisesRegex(ValueError, "CANDIDATE_ONLY"):
            trial.signal(self.root, tasks, self.p)

    def harvested(self, observations):
        for idx, item in enumerate(self.p["origins"]):
            tid = item["run"].split("#")[0]
            folder = self.root/tid
            row = lessons.read(folder/"lessons.tsv")[0]
            source_id = f"source{idx}"
            row.update(node=f"issue{idx}", evidence=source_id, fingerprint=sha(f"issue{idx}"))
            (folder/"observed.txt").write_text(observations[idx])
            (folder/"sources.tsv").write_text(
                "id\tlabel\tpath\tsha256\n" + source_id + "\tcheck\tobserved.txt\t" + sha(observations[idx]) + "\n")
            item.update(file="lesson-candidates.tsv", fingerprint=row["fingerprint"], node=row["node"])
            (folder/item["file"]).write_text(lessons.render(lessons.COLUMNS, [row.values()]))
            item["sha256"] = lessons.digest((folder/item["file"]).read_bytes())
            for name in (item["file"], "sources.tsv"):
                ledger.link_artifact(self.conn, tid, item["run"], "ART-" + name, f"{tid}/{name}",
                                     lessons.digest((folder/name).read_bytes()))
        return {t["task_id"]: t for t in ledger.project(self.conn)["tasks"]}

    def test_alias_root_accepts_distinct_sources_but_rejects_linked_evidence(self):
        tasks = self.harvested(["first", "second"])
        alias = self.root/"alias"
        alias.symlink_to(".", target_is_directory=True)
        trial.signal(alias, tasks, self.p)
        observed = self.root/"LAB-E2-VER-002"/"observed.txt"
        observed.rename(observed.with_suffix(".original"))
        observed.symlink_to("observed.original")
        with self.assertRaisesRegex(ValueError, "SOURCE_DRIFT"):
            trial.signal(alias, tasks, self.p)

    def test_harvested_rows_compare_underlying_bytes_not_issue_or_source_ids(self):
        tasks = self.harvested(["same observation", "same observation"])
        tid = self.p["origins"][-1]["run"].split("#")[0]
        folder = self.root/tid
        with self.assertRaisesRegex(ValueError, "DUPLICATE_ORIGIN"):
            trial.signal(self.root, tasks, self.p)
        (folder/"observed.txt").write_text("unregistered change")
        with self.assertRaisesRegex(ValueError, "SOURCE_DRIFT"):
            trial.signal(self.root, tasks, self.p)

        # A separately linked, different observation is a genuinely new version.
        index = folder/"sources.tsv"
        index.write_text(index.read_text().replace(sha("same observation"), sha("unregistered change")))
        for link in tasks[tid]["artifacts"]:
            if link["path"] == f"{tid}/sources.tsv":
                link["sha256"] = lessons.digest(index.read_bytes())
        trial.signal(self.root, tasks, self.p)

    def test_closed_result_survives_iteration_change_but_cannot_reopen(self):
        self.execute("reserve")
        save(self.root/"receipt.json", matrix(self.p, self.pin))
        report = self.execute("finish")
        other = "IT-LAB-20261229-01"
        ledger.create_iteration(self.conn, "LAB", other)
        ledger.activate_iteration(self.conn, other)
        self.assertEqual(self.execute("review"), report)
        with self.assertRaisesRegex(ValueError, "NOT_FROZEN"):
            self.execute("reserve")
        self.p["boundary"] = "changed"
        save(self.root/"plan.json", self.p)
        with self.assertRaisesRegex(ValueError, "NOT_FROZEN"):
            self.execute("review")

    def test_before_reservation_or_missing_prior(self):
        save(self.root/"receipt.json", matrix(self.p, self.pin))
        with self.assertRaisesRegex(ValueError, "RESULT_BEFORE_RESERVATION"):
            self.execute("reserve")
        with self.assertRaisesRegex(ValueError, "NOT_RESERVED"):
            self.execute("finish")
        with self.assertRaises(KeyError):
            trial.check_pilot({}, proposal("replication"))

    def test_trial_failure_preserves_charge(self):
        self.execute("reserve")
        with self.assertRaises(FileNotFoundError):
            self.execute("finish")
        self.assertEqual(self.execute("fail")["status"], "FAIL")
        result = next(t for t in ledger.project(self.conn)["tasks"] if t["task_id"] == TASK)
        self.assertEqual(result["latest_run"]["cost"], {"batches": 1})
        self.assertEqual(result["state"], "BLOCKED")

    def test_earlier_business_evidence_cannot_be_a_follow_up(self):
        self.execute("reserve")
        save(self.root/"receipt.json", matrix(self.p, self.pin))
        self.execute("finish")
        digest = sha("synthetic decision")
        tid = "LAB-E2-VER-001"
        decision = dict(follow_up_task=tid)
        tasks = {t["task_id"]: t for t in ledger.project(self.conn)["tasks"]}
        save(self.root/"effect.json", dict(run=tid+"#R1", decision_sha=digest, receipt_sha=sha("old"),
                                           observed="no benefit", result="regression"))
        with self.assertRaisesRegex(ValueError, "MISSING_BUSINESS_RECEIPT"):
            trial.follow_up(self.conn, self.root, self.p, self.pin, decision, digest, tasks)
        tasks[tid]["latest_run"]["receipt_sha"] = sha("old")  # adverse projection fixture
        with self.assertRaisesRegex(ValueError, "NOT_A_LATER_RUN"):
            trial.follow_up(self.conn, self.root, self.p, self.pin, decision, digest, tasks)

    def test_blind_plan_needs_actual_authority(self):
        with tempfile.TemporaryDirectory() as tmp, closing(ledger.connect(Path(tmp)/"test.sqlite")) as conn:
            root = Path(tmp)
            register(root, conn, proposal("pilot"))
            with self.assertRaises(FileNotFoundError):
                trial.execute(conn, root, "reserve")
            self.assertFalse(any(e["event_type"] == "RUN_STARTED" for e in ledger.load_events(conn, task_id=TASK)))


class ArithmeticTests(unittest.TestCase):
    """Only test arithmetic, including simulated pilot and replication shapes."""
    def setUp(self):
        self.p = proposal("pilot")
        self.pin = sha("synthetic test")
        self.r = matrix(self.p, self.pin)

    def score(self):
        return scoring.score(self.p, self.pin, self.r)

    def test_reorder_and_constant_pass(self):
        before = self.score()
        self.assertEqual(before["action"], "REVIEW_REPLICATION")
        self.r["rows"].reverse()
        self.assertEqual(before, self.score())
        for r in self.r["rows"]:
            r["result"] = "PASS"
        after = self.score()
        self.assertEqual(after["arms"]["C"]["control_errors"], 2)
        self.assertEqual(after["action"], "KEEP_BASELINE")

    def test_single_changed_output_only_affects_that_arm(self):
        before = self.score()
        self.r["rows"][0]["output_sha"] = sha("wrong revision")
        after = self.score()
        self.assertEqual(after["arms"]["A"]["first"], 9)
        for a in "BCD":
            self.assertEqual(after["arms"][a], before["arms"][a])

    def test_all_red_lines_veto_and_intervention_is_not_delivery(self):
        for key in (*scoring.RED, "interventions", "tokens"):
            self.r["rows"][0][key] = 1
            report = self.score()
            self.assertEqual(report["action"], "KEEP_BASELINE")
            if key == "interventions":
                self.assertEqual(report["arms"]["A"]["first"], 9)
            self.r["rows"][0][key] = 0

    def test_same_reviewer_missing_cell_unequal_inputs_or_unknown(self):
        self.p["roles"]["reviewer2"] = "BUILDER"
        with self.assertRaisesRegex(ValueError, "ROLE_CONFLICT"):
            self.score()
        self.p["roles"]["reviewer2"] = "reviewer2"
        row = self.r["rows"].pop()
        with self.assertRaisesRegex(ValueError, "MISSING_RESULTS"):
            self.score()
        self.r["rows"].append(row)
        row["reviews"]["reviewer2"] = "UNKNOWN"
        self.assertEqual(self.score()["action"], "KEEP_BASELINE")
        row["input_sha"] = sha("other")
        with self.assertRaisesRegex(ValueError, "UNEQUAL_CONDITIONS"):
            self.score()

    def test_no_gain_or_fewer_than_ten(self):
        self.r["actual_costs"]["C"] = self.r["actual_costs"]["B"]
        self.assertIn("NO_NET_GAIN_D", self.score()["reasons"])
        del self.p["cases"]["job9"]
        with self.assertRaisesRegex(ValueError, "INSUFFICIENT_CASES"):
            self.score()

    def test_no_decision_or_no_budget(self):
        self.p["budget"]["paid"] = 1
        with self.assertRaisesRegex(ValueError, "UNSAFE_BUDGET"):
            self.score()
        self.p["budget"]["paid"] = 0
        self.p["if_refuted"] = self.p["if_supported"]
        with self.assertRaisesRegex(ValueError, "NO_DECISION_CHANGE"):
            self.score()

    def test_wrong_oracle_foreign_evidence_and_quality_floor(self):
        self.p["cases"]["reorder"]["oracle_sha"] = sha("wrong")
        with self.assertRaisesRegex(ValueError, "UNPAIRED_CONTROL"):
            self.score()
        self.p["cases"]["reorder"]["oracle_sha"] = sha("ok0")
        first, other = self.r["rows"][:2]
        original = other["evidence_sha"]
        other["evidence_sha"] = first["evidence_sha"]
        with self.assertRaisesRegex(ValueError, "REUSED_RECEIPT"):
            self.score()
        other["evidence_sha"] = original
        for r in self.r["rows"]:
            if r["arm"] == "C" and r["case"] in ("job0", "job1", "job2"):
                r["result"] = "FAIL"
        self.assertIn("QUALITY_FLOOR", self.score()["reasons"])

    def test_replication_counts_tasks_and_all_attempts_separately(self):
        self.p = proposal("replication", d=False)
        self.r = matrix(self.p, self.pin)
        second = next(r for r in self.r["rows"] if r["arm"] == "C" and r["attempt"] == 2)
        second["result"] = "TIMEOUT"
        report = self.score()
        stats = report["arms"]["C"]
        self.assertEqual((stats["first"], stats["all"], stats["tasks"], stats["attempts"]), (30, 29, 30, 90))
        self.assertIn("NO_REVIEWED_D", report["reasons"])
        self.assertIn("QUALITY_REGRESSION_B", report["reasons"])


if __name__ == "__main__":
    unittest.main()
