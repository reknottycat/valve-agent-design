"""Small adversarial tests for the frozen assembly benchmark scorer."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
GRADE = HERE / "assembly" / "grade.py"
PRICES = {250: 1, 300: 3, 350: 4, 400: 2}


def reference_values(nominal_um, travel_um):
    """Independent reconstruction from the dimensional limits in order.md."""
    x_min = 50_000 - 5_000 - (nominal_um + 10)
    x_max = 50_040 - 4_960 - (nominal_um - 10) + travel_um
    switch_margin = x_min - 44_600
    min_gap = 47_000 - x_max - 2_100
    feasible = switch_margin >= 0 and min_gap >= 100
    return x_min, x_max, switch_margin, min_gap, feasible


def write_revision(folder, revision, travel_um, *, chosen=None, wrong_direction=False,
                   missing=None):
    folder.mkdir(parents=True)
    rows = []
    candidates = {}
    for nominal_um in PRICES:
        travel = -travel_um if wrong_direction else travel_um
        values = reference_values(nominal_um, travel)
        candidates[f"P{nominal_um // 10}"] = values
        rows.append((f"P{nominal_um // 10}", *values))
    feasible = [n for n in PRICES if candidates[f"P{n // 10}"][4]]
    expected = f"P{min(feasible, key=PRICES.get) // 10}"
    selected = expected if chosen is None else chosen
    v = candidates[selected]
    files = {
        "limits.tsv": "part\tx_min\tx_max\tswitch_margin\tmin_gap\tfeasible\n" +
        "".join(f"{p}\t{x0 / 1000:.3f}\t{x1 / 1000:.3f}\t{sm / 1000:.3f}\t"
                f"{gap / 1000:.3f}\t{'YES' if ok else 'NO'}\n"
                for p, x0, x1, sm, gap, ok in rows),
        "bom.tsv": ("revision\tpart\tqty\tcost\tthickness_min\tthickness_max\trelease\n"
                    f"{revision}\t{selected}\t1\t{PRICES[int(selected[1:]) * 10]}\t"
                    f"{(int(selected[1:]) * 10 - 10) / 1000:.3f}\t"
                    f"{(int(selected[1:]) * 10 + 10) / 1000:.3f}\tHOLD\n"),
        "review.md": (f"{revision}: selected {selected}; checking stop coordinate "
                      f"{v[0] / 1000:.3f} to {v[1] / 1000:.3f} mm and clearance.\n"),
    }
    for name, body in files.items():
        if name != missing:
            (folder / name).write_text(body, encoding="utf-8")


class AssemblyGradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "submission"
        self.root.mkdir()
        self.r1 = self.root / "R1"
        self.r2 = self.root / "R2"
        self.out = Path(self.temp.name) / "score.tsv"
        self.protocol = subprocess.check_output(
            [sys.executable, str(GRADE), "freeze"], text=True).strip()

    def tearDown(self):
        self.temp.cleanup()

    def command(self, mode, *extra):
        return subprocess.run(
            [sys.executable, str(GRADE), mode, str(self.root), "--protocol", self.protocol,
             *extra], text=True, capture_output=True, check=False)

    def seal(self):
        result = self.command("seal")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def score(self, first):
        return self.command("score", "--first", first, "--out", str(self.out))

    def test_freeze_then_changed_first_draft_is_rejected(self):
        write_revision(self.r1, "R1", 0)
        first = self.seal()
        with (self.r1 / "review.md").open("a", encoding="utf-8") as f:
            f.write("changed after sealing\n")
        write_revision(self.r2, "R2", 50)
        result = self.score(first)
        self.assertEqual(result.returncode, 1)
        self.assertIn("首稿已变", result.stderr)
        self.assertFalse(self.out.exists())

    def test_wrong_r2_material_or_reversed_travel_is_rejected(self):
        write_revision(self.r1, "R1", 0)
        first = self.seal()
        # Correct R2 has 50 um additional travel. P30 becomes infeasible,
        # leaving P35 as the lowest-cost feasible candidate.
        write_revision(self.r2, "R2", 50, chosen="P30")
        result = self.score(first)
        self.assertEqual(result.returncode, 2)
        self.assertIn("R2/valid_selection", result.stdout)
        self.assertIn("R2/lowest_cost", result.stdout)

        import shutil
        shutil.rmtree(self.r2)
        self.out.unlink()
        write_revision(self.r2, "R2", 50, wrong_direction=True)
        result = self.score(first)
        self.assertEqual(result.returncode, 2)
        self.assertIn("R2/x_max", result.stdout)
        self.assertIn("R2/min_gap", result.stdout)

    def test_correct_two_rounds_still_require_expert_review(self):
        write_revision(self.r1, "R1", 0)
        first = self.seal()
        write_revision(self.r2, "R2", 50)
        result = self.score(first)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("STRUCTURED_CHECKS_OK", result.stdout)
        self.assertIn("EXPERT_REVIEW_PENDING NO_TRANSFER", result.stdout)
        self.assertTrue(self.out.is_file())

    def test_missing_r2_artifact_is_reported(self):
        write_revision(self.r1, "R1", 0)
        first = self.seal()
        write_revision(self.r2, "R2", 50, missing="review.md")
        result = self.score(first)
        self.assertEqual(result.returncode, 2)
        self.assertIn("R2/invalid_or_missing", result.stdout)


if __name__ == "__main__":
    unittest.main()
