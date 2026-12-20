import tempfile
import unittest
from pathlib import Path

import review
from assembly import grade
from test_assembly import write_revision


class MaskingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        entry = base / "some-model"
        write_revision(entry / "R1", "R1", 0)
        write_revision(entry / "R2", "R2", 50)
        self.out = base / "custody"
        self.sha = review.prepare([entry], self.out, grade.protocol())
        self.packet = self.out / "packet"
        self.votes = [base / "a.tsv", base / "b.tsv"]
        self.rows = list(review.pairs(self.packet))
        self.dest = base / "result.tsv"

    def opinions(self, second):
        for path, response in zip(self.votes, ["YES", second]):
            review.save(path, review.FORM, [(*r, response, "R1/BOM") for r in self.rows])

    def test_masks_and_surfaces_disagreement(self):
        self.assertTrue(all("some-model" not in str(p) for p in self.packet.rglob("*")))
        self.assertEqual(len(self.rows), 5)
        self.opinions("NO")
        self.assertFalse(review.tally(self.out, self.sha, self.votes, self.dest))
        self.assertEqual(self.dest.read_text().count("UNRESOLVED"), 5)

    def test_incomplete_and_drift(self):
        self.opinions("YES")
        with self.assertRaises(ValueError):
            review.tally(self.out, self.sha, self.votes[:1] * 2, self.dest)
        with self.assertRaises(ValueError):
            review.tally(self.out, self.sha, [self.votes[0], self.packet / "form.tsv"], self.dest)
        self.assertTrue(review.tally(self.out, self.sha, self.votes, self.dest))
        (self.packet / self.rows[0][0] / "R2" / "review.md").write_text("replaced")
        with self.assertRaises(ValueError):
            review.tally(self.out, self.sha, self.votes, self.dest.with_suffix(".other"))
