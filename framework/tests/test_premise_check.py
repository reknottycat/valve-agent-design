"""One prospective single-event comparison and negative controls."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import itertools
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import premise_check as check
from test_study_gate import STUDY

SCOPE = "rA\tclosed\tjoint\tcontinuity\tcamera"
PLAN = {k: STUDY[k] for k in ("main.md", "first.tsv", "target.tsv")}
PLAN["predictions.tsv"] = (check.PLAN + "\njoint\t" + SCOPE +
                           "\tseparated\tcontinuous\tcontact stays intact [E02]")


def measured(plan, result="continuous"):
    return {**plan, "later.md": STUDY["later.md"], "challenge.tsv": STUDY["challenge.tsv"],
            "observations.tsv": check.OBS + "\n" + SCOPE + "\t" + result + "\tL01"}


def lock(folder, files, name):
    lines = []
    for filename, text in files.items():
        raw = text.encode("utf-8")
        (folder / filename).write_bytes(raw)
        lines.append(sha256(raw).hexdigest() + "  " + filename)
    manifest = folder / name
    raw = "\n".join(lines).encode()
    manifest.write_bytes(raw)
    return ["--" + name, manifest, "--" + name + "-digest", sha256(raw).hexdigest()]


class TestComparison(unittest.TestCase):
    def test_before_and_after(self):
        self.assertEqual(check.compare(PLAN), (0, "DISJOINT_PREDICTIONS"))
        self.assertEqual(check.compare(PLAN, measured(PLAN)), (0, "CHALLENGE_PREMISE"))
        self.assertEqual(check.compare(PLAN, measured(PLAN, "separated")), (0, "CHALLENGE_RIVAL"))
        self.assertEqual(check.compare(PLAN, measured(PLAN, "intermittent")), (1, "REOPEN_BOTH"))
        with self.assertRaises(ValueError):
            check.compare(PLAN, measured(PLAN, "unresolved"))

    def test_all_overlapping_predictions_and_outcomes(self):
        names = ["left", "right", "stable"]
        sets = [set(items) for r in range(1, len(names)+1) for items in itertools.combinations(names, r)]
        for a, b in itertools.product(sets, repeat=2):
            new = PLAN["predictions.tsv"].replace("separated\tcontinuous", ",".join(sorted(a)) +
                                                  "\t" + ",".join(sorted(b)))
            plan = {**PLAN, "predictions.tsv": new}
            self.assertEqual(check.compare(plan)[0], int(a == b))
            for observed in [*names, "other"]:
                rc, result = check.compare(plan, measured(plan, observed))
                self.assertEqual(rc == 0, observed in a.symmetric_difference(b))
                self.assertEqual(result == "BOTH_COMPATIBLE", observed in a.intersection(b))
                self.assertEqual(result == "REOPEN_BOTH", observed not in a.union(b))

    def test_metadata_mismatch_cannot_falsify(self):
        for label in SCOPE.split("\t"):
            evidence = measured(PLAN)
            evidence["observations.tsv"] = evidence["observations.tsv"].replace("\n" + SCOPE,
                    "\n" + SCOPE.replace(label, "other"))
            self.assertEqual(check.compare(PLAN, evidence), (1, "OUT_OF_SCOPE"))

    def test_unknown_and_conflicting_reports(self):
        evidence = measured(PLAN)
        evidence["challenge.tsv"] = evidence["challenge.tsv"].replace("tested", "untested")
        self.assertEqual(check.compare(PLAN, evidence), (1, "OBSERVATION_PENDING"))
        self.assertEqual(check.compare(PLAN, measured(PLAN, "unknown")), (1, "OBSERVATION_PENDING"))
        evidence = measured(PLAN)
        evidence["later.md"] += "\nL02 evidence of separation"
        row = "\n" + SCOPE + "\tseparated\tL02"
        evidence["observations.tsv"] += row
        self.assertEqual(check.compare(PLAN, evidence), (1, "CONFLICTING_OBSERVATIONS"))
        evidence["observations.tsv"] = check.OBS + row
        self.assertEqual(check.compare(PLAN, evidence), (1, "REVIEW_MIXED_SCOPE_OR_REFERENCE"))

    def test_reject_renamed_target_retrofit_uncited_or_duplicate_observation(self):
        for old, new in [("\njoint", "\noffset"), ("rA", "unknown"), ("[E02]", "[L01]"),
                         ("separated", "unknown"), ("separated", "separated,separated")]:
            altered = {**PLAN, "predictions.tsv": PLAN["predictions.tsv"].replace(old, new)}
            with self.assertRaises(ValueError):
                check.compare(altered)
        for ref in ["L01", "L99"]:
            evidence = measured(PLAN)
            evidence["observations.tsv"] += "\n" + SCOPE + "\tseparated\t" + ref
            with self.assertRaisesRegex(ValueError, "BAD_OBSERVATION_SOURCE"):
                check.compare(PLAN, evidence)
        with self.assertRaisesRegex(ValueError, "EARLY_PLAN_CHANGED"):
            check.compare(PLAN, {**measured(PLAN), "target.tsv": STUDY["target.tsv"] + " changed"})

    def test_unexamined_challenge_only_marks_affected_rows(self):
        data = {**STUDY, "challenge.tsv": STUDY["challenge.tsv"].replace("tested", "untested")}
        for stage in ("challenge", "update"):
            message, = [line for line in check.gate.evaluate(stage, data) if line.startswith("EVIDENCE_PENDING")]
            self.assertEqual(message.split()[1], "joint,test,offset,give,study")
            self.assertNotIn("spare", message)

    def test_two_receipts_previous_version_and_time_boundary(self):
        with TemporaryDirectory() as name:
            folder = Path(name)
            before = lock(folder, PLAN, "before")
            def run(extra=()):
                return subprocess.run([sys.executable, "-IB", check.__file__, "--folder", folder,
                                       *before, *extra], text=True, capture_output=True)
            self.assertEqual(run().returncode, 0)
            after = lock(folder, measured(PLAN), "after")
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run(after).returncode, 0)
            self.assertEqual(run(after[:-2]).returncode, 2)
            new = measured(PLAN, "unknown")
            self.assertEqual(run(lock(folder, new, "after")).returncode, 1)
            new["predictions.tsv"] = new["predictions.tsv"].replace("separated", "stable")
            changed = run(lock(folder, new, "after"))
            self.assertEqual(changed.returncode, 2)
            self.assertIn("CHANGED_predictions.tsv", changed.stderr)


if __name__ == "__main__":
    unittest.main()
