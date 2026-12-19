"""Research boundary and input binding tests for previously missed failures."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import study_gate as gate

FIRST = "\n".join([
    gate.FIRST,
    "ref\tbase\t-\tE01\tleave reference unchanged",
    "cause\trisk\tref\tE02\talignment might change",
    "joint\tlink\tcause\t-\tsome contact could be lost",
    "test\tcheck\tjoint\tE02\tobserve continuity",
    "spare\tcheck\tref\tE01\tindependent reference",
    "offset\toption\ttest\t-\tchange position",
    "give\toption\tjoint\t-\tcompliant connection",
    "study\tpick\toffset,give\t-\treview offset first",
])
STUDY = {
    "main.md": "E01 base includes 0.040 mm\nE02 unused joint",
    "note.md": "重新核实偏置 [E01]",
    "study.md": "位置和传递 [E02]",
    "focus.tsv": gate.coverage.FOCUS + "\nmap\ta\tb\tc\t-\tE01\tstudy transfer",
    "links.tsv": gate.coverage.LINKS + "\nstart\ta\tb\tseen\tE02\tjoint",
    "first.tsv": FIRST,
    "target.tsv": gate.TARGET + "\njoint\tE02\tassumes contact is lost",
    "later.md": "L01 continuous witness",
    "challenge.tsv": gate.CHALLENGE + "\njoint\ttested\tL01\twitness remained continuous",
    "contrast.md": "新的观察反对原假说 [L01]",
    "update.tsv": gate.UPDATE + "\n" + "\n".join(
        f"{key}\t{action}\t{src}\tstate assessed" for key, action, src in [
            ("ref", "keep", "E01"), ("cause", "keep", "E02"), ("joint", "change", "L01"),
            ("test", "verify", "L01"), ("spare", "keep", "E01"), ("offset", "drop", "L01"),
            ("give", "open", "L01"), ("study", "change", "L01")])
}


class TestGate(unittest.TestCase):
    def test_complete_review(self):
        for stage in gate.STAGES:
            result = gate.evaluate(stage, STUDY)
            if stage == "update":
                self.assertIn("spare\tcheck\tref\t-\tkeep\tUNCHALLENGED", result)
                self.assertIn("test\tcheck\tjoint\tjoint\tverify\tREOPEN", result)
                self.assertIn("DECLARED_TESTED SEMANTIC_REVIEW_REQUIRED", result)

    def test_cannot_assert_tested_by_relabeling_unseen_target(self):
        for stage, name, old, new in [
            ("A", "note.md", "E01", "L01"), ("A", "note.md", "E01", "E99"),
            ("C", "first.tsv", "base", "option"), ("C", "first.tsv", "E02", "L01"),
            ("C", "first.tsv", "offset,give", "offset"),
            ("C", "first.tsv", "ref\tE02", "study\tE02"),
            ("target", "target.tsv", "joint", "study"), ("target", "target.tsv", "joint", "spare"),
            ("challenge", "challenge.tsv", "joint", "cause"),
            ("challenge", "challenge.tsv", "L01", "E01"),
            ("update", "update.tsv", "\tverify", "\tkeep"),
            ("update", "update.tsv", "joint\tchange\tL01", "joint\tchange\tE01"),
            ("update", "update.tsv", "offset\tdrop\tL01", "offset\tdrop\tE01"),
            ("update", "update.tsv", "L01", "E01"),
            ("contrast", "contrast.md", "L01", "E01"),
        ]:
            with self.subTest(stage=stage, name=name, old=old, new=new), self.assertRaises(ValueError):
                gate.evaluate(stage, {**STUDY, name: STUDY[name].replace(old, new)})

    def test_explicit_untested_stays_untested(self):
        data = {**STUDY, "challenge.tsv": STUDY["challenge.tsv"].replace("tested", "untested")}
        self.assertIn("DECLARED_UNTESTED", gate.evaluate("update", data)[0])

    def test_prose_numbers_even_without_units_and_missing_authority(self):
        for s in ("2", "0.040 mm", "３", "一毫米", "百分之三", "²", "⁴", "[@wrong]", "[L01]",
                  "压力设为三。", "The load is 三 kN.", "设计值为两。", "three mm", "两点三",
                  "[Eoops]", "三\u200b毫米"):
            with self.subTest(s=s), self.assertRaises(ValueError):
                gate.evaluate("A", {**STUDY, "note.md": "见事实 [E01] " + s})
        gate.qualitative("复核 [@M03] 的位置 [E01]", {"E01"}, {"M03"}, cite="E")
        gate.qualitative("有两个可能的原因，先核对一致性 [E01]", {"E01"}, set(), cite="E")

    def test_no_cross_stage_citation_or_ambiguous_source(self):
        for name in ["main.md", "later.md"]:
            with self.assertRaises(ValueError):
                gate.evaluate("update", {**STUDY, name: STUDY[name] + "\n" + STUDY[name]})

    def test_no_premature_feedback(self):
        self.assertEqual(gate.evaluate("B", STUDY), [])
        self.assertTrue(gate.evaluate("B", STUDY, screen=True))

    def test_manifest_and_cli(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            manifest = folder / "receipt"
            receipt = []
            for name in ("main.md", *gate.STAGES["B"]):
                raw = STUDY[name].encode()
                (folder / name).write_bytes(raw)
                receipt.append(sha256(raw).hexdigest() + "  " + name)
            manifest.write_text("\n".join(receipt) + "\n", encoding="utf-8")
            digest = sha256(manifest.read_bytes()).hexdigest()
            def execute(*args):
                return subprocess.run([sys.executable, "-IB", gate.__file__, "--folder", tmp,
                                       "--stage", "B", *args], capture_output=True, text=True)
            args = ("--screen", "--manifest", manifest, "--digest", digest)
            self.assertEqual(execute("--check").returncode, 0)
            self.assertNotIn("尚未连通", execute("--check").stdout)
            self.assertEqual(execute("--check", "--screen").returncode, 2)
            self.assertEqual(execute(*args, "--trusted-sha256", digest).returncode, 2)
            self.assertIn("尚未连通 a 经 b 到 c", execute(*args).stdout)
            self.assertEqual(execute(*args[:-1], "bogus").returncode, 2)
            (folder / "parts.tsv").write_text("extra")
            self.assertEqual(execute(*args).returncode, 2)
            (folder / "parts.tsv").unlink()
            (folder / "focus.tsv").write_text("tampered")
            self.assertEqual(execute(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
