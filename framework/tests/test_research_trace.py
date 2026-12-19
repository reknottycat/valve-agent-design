"""Failures the fixed component graph cannot audit in an analyst's own graph."""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import research_trace as trace


class ResearchTrace(unittest.TestCase):
    def setUp(self):
        self.sources = {
            "main.md": "Plate translates. Seal untested. Independent bracket.",
            "first.tsv": "\n".join([
                trace.FIRST,
                "B\tbase\t-\tPlate translates\tReference",
                "U\tcheck\t-\tIndependent bracket\tMounting interface",
                "H\trisk\tB\tSeal untested\tLoss of support?",
                "L\tlink\tH\t-\tLateral motion possible",
                "C\tcheck\tL\t-\tCheck travel",
                "X\toption\tC\t-\tChange retention",
                "Y\toption\tH,U\t-\tRoute load elsewhere",
                "P\tpick\tX,Y\t-\tInvestigate X",
            ]),
            "later.md": "Bearing sample. Shorter stroke.",
            "challenge.tsv": trace.CHALLENGE + "\nnorth\tL\tShorter stroke\tMotion may stop",
            "update.tsv": "\n".join([
                trace.UPDATE,
                "B\tkeep\t-\tReference",
                "U\tkeep\t-\tUnrelated",
                "H\tkeep\t-\tIndependent",
                "L\topen\tShorter stroke\tRecheck",
                "C\tverify\t-\tRechecked",
                "X\tchange\t-\tAlter approach",
                "Y\tkeep\t-\tStill viable",
                "P\tchange\t-\tPrioritize Y",
            ])
        }

    def test_transitive_effect_and_unrelated_control(self):
        rows = trace.replay(self.sources, "north")
        self.assertEqual([r[0] for r in rows if r[-1] == "REOPEN"], ["L", "C", "X", "P"])
        self.assertEqual(rows[-1][3], "L,P,X")
        self.assertEqual(rows[-2][-1], "UNCHALLENGED")

    def test_new_change_reopens_separate_branch(self):
        self.sources["update.tsv"] = self.sources["update.tsv"].replace("U\tkeep", "U\tdrop")
        rows = trace.replay(self.sources, "north")
        self.assertEqual(rows[-2][3:], ("U", "keep", "STALE_KEEP"))
        self.assertEqual(rows[-1][3], "L,P,U,X")

    def test_no_future_evidence_disconnected_claims_or_cycles(self):
        for old, new in (("Seal untested", "Shorter stroke"), ("H\trisk\tB", "H\trisk\tL"),
                         ("link\tH", "link\t-"), ("pick\tX,Y", "pick\tX")):
            copy = dict(self.sources)
            copy["first.tsv"] = copy["first.tsv"].replace(old, new)
            with self.subTest(new=new), self.assertRaises(ValueError):
                trace.replay(copy, "north")

    def test_wrong_arm_and_missing_review(self):
        with self.assertRaises(ValueError):
            trace.replay(self.sources, "south")
        self.sources["update.tsv"] = self.sources["update.tsv"].rsplit("\n", 1)[0]
        with self.assertRaises(ValueError):
            trace.replay(self.sources, "north")

    def test_partial_or_ambiguous_evidence_is_not_a_locator(self):
        self.assertFalse(trace.cited("base", "baseline by itself"))
        self.assertFalse(trace.cited("base", "data_base"))
        self.assertFalse(trace.cited("热量上升", "传热量上升导致变化"))
        self.assertFalse(trace.cited("Plate translates", "Plate translates.", "Plate translates."))
        self.assertTrue(trace.cited("E08 热量上升", "E08 热量上升。"))
        self.assertTrue(trace.cited("Plate translates", "Plate translates."))

    def test_first_stage_never_requires_future_facts_and_rejects_tampering(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            manifest = root / "SHA256SUMS"
            names = ["main.md", "first.tsv"]
            for name in names:
                (root / name).write_text(self.sources[name], encoding="utf-8")
            manifest.write_text("".join(sha256((root / name).read_bytes()).hexdigest()
                                        + "  " + name + "\n" for name in names))
            files = trace.read_files(root, manifest, "first")
            self.assertTrue(all(r[-1] == "UNCHALLENGED" for r in trace.replay(files, "north")))
            (root / "main.md").write_text("Different facts")
            with self.assertRaises(ValueError):
                trace.read_files(root, manifest, "first")


if __name__ == "__main__":
    unittest.main()
