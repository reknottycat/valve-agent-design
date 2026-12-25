"""Fixed WH14 recovery chain: state mapping, booking boundary and stop signals.

Every case runs the real WF tools in a disposable git repository with a
temporary ledger. No network or model call is reached: the local fixture text
selects no public topic, and provider transport is never mocked as a receipt.
"""
import csv
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import research_sources as sources


class Chain(unittest.TestCase):
    TOOL_NAMES = ("research_trace", "research_preflight", "engineering_workflow",
                  "research_consult", "association_study", "next_action", "failure_review",
                  "consult_budget", "research_sources", "research_providers", "research_actions",
                  "research_scope", "research_originals", "scientific_research",
                  "simulation_scope", "simulation_research", "drawing_gate")
    ORDER = "评估轴承座载荷，做热力仿真对照。"
    NEUTRAL = ("请核对这个反例。原记录说甲，后来报告说乙。本件外形不变。"
               "位置需要调整。方案甲先保留。方案乙也可行。最后需要取舍。")
    NEUTRAL_FIRST = ("id\tkind\tneeds\tanchor\tclaim\n"
                     "Datum\tbase\t-\t本件外形不变\t现物外形保持原样，只核对记录里的说法。\n"
                     "Bend\trisk\tDatum\t后来报告说乙\t后来说法不同，需要核对。\n"
                     "Seat\tlink\tBend\t原记录说甲\t原来说法要放在一起看。\n"
                     "Place\tcheck\tDatum\t位置需要调整\t先确认是否真的需要改动。\n"
                     "Brace\toption\tPlace\t方案甲先保留\t保留原来的做法作为备选。\n"
                     "Access\toption\tPlace\t方案乙也可行\t另一个备选做法。\n"
                     "Choice\tpick\tBrace,Access\t最后需要取舍\t两者之间需要作出选择。\n")
    NEUTRAL_TASKS = ("id\tpriority\tcondition\tobservation\texpected\topposite\tdecision\n"
                     "Bend\tP0\t日常情况\t观察实际报告\t说法一致\t说法不同\t需要核对\n"
                     "Seat\tP0\t日常情况\t观察实际记录\t记录一致\t记录不同\t需要并看\n"
                     "Place\tP0\t日常情况\t观察实际位置\t不用改动\t需要改动\t先确认是否需要改动\n")

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.repo = self.root / "repo"
        self.tools = self.repo / "framework/tools"
        self.tools.mkdir(parents=True)
        for name in self.TOOL_NAMES:
            shutil.copyfile(TOOLS / (name + ".py"), self.tools / (name + ".py"))
        (self.repo / "framework/standards").mkdir(parents=True)
        shutil.copyfile(TOOLS.parent / "standards/standards_adapter.py",
                        self.repo / "framework/standards/standards_adapter.py")
        shutil.copytree(ROOT / ".agents", self.repo / ".agents")
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        (self.evidence / "source.txt").write_text("bearing housing design trial, 12 to 18 N")
        sha = hashlib.sha256((self.evidence / "source.txt").read_bytes()).hexdigest()
        (self.root / "simulation-plan.tsv").write_text(
            "branch\trevision\tcondition\tparameter\tunit\trequired_for\n"
            "A\tV1\tcold\tload\tN\tdesign\n"
            "A\tV1\tcold\tmissing\tN\tdesign\n"
            "A\tV1\tcold\tobserved\tN\tphysical\n"
            "B\tV1\thot\tk\tW/K\tdesign\n")
        (self.root / "simulation-inputs.tsv").write_text(
            "branch\trevision\tcondition\tparameter\tunit\tkind\tlower\tupper\t"
            "source\tsha256\tanchor\trationale\n"
            f"A\tV1\tcold\tload\tN\tRANGE\t12\t18\tsource.txt\t{sha}\t12 to 18 N\tsensitivity\n")
        self.library_dir = self.root / "lib"
        self.library_dir.mkdir()
        (self.library_dir / "doc.txt").write_text("unrelated neutral notice text")
        self.library = self.root / "library.tsv"
        sources.register(self.library, [(self.library_dir, "R1", None)])
        self.topics = self.root / "topics.tsv"
        self.topics.write_text("parameter\tquery\nmissing\tbearing load\n")

    def cli(self, tool, *args):
        return subprocess.run([sys.executable, "-IB", str(self.tools / tool), *map(str, args)],
                              capture_output=True, text=True, cwd=self.root)

    def start(self, name, decision, *, text=None, why=""):
        order = self.root / f"order-{name}.md"
        order.write_text(text if text is not None else self.ORDER)
        args = ["start", self.root / name, order, self.root / "simulation-plan.tsv",
                self.root / "simulation-inputs.tsv", "--decision", decision]
        if why:
            args += ["--why", why]
        return self.cli("engineering_workflow.py", *args)

    def consult(self, name):
        lines = (self.root / name / "consult.tsv").read_text().splitlines()
        return dict(zip(lines[0].split("\t"), lines[1].split("\t")))

    def ledger(self, name):
        key = self.consult(name)["key"]
        directory = self.repo / ".git/wf001-consult" / key
        rows = list(csv.DictReader((directory / "consult-budget.tsv").read_text().splitlines(),
                                   delimiter="\t"))
        return directory, rows

    def limits(self, name):
        return self.cli("engineering_workflow.py", "consult-status", self.root / name).stdout

    def reply(self, name, i=1, text="Consider the support direction."):
        note = self.root / f"note-{name}.md"
        note.write_text(text)
        return self.cli("engineering_workflow.py", "reply", self.root / name, note,
                        "--round", str(i), "--author", "reader")

    def lookup(self, name, query, i=1):
        return self.cli("engineering_workflow.py", "lookup", self.root / name, query,
                        "--round", str(i))

    def advise(self, name, *, purpose="design", branch="A"):
        p = self.cli("simulation_research.py", self.root / name, "--root", self.evidence,
                     "--revision", "V1", "--branch", branch, "--purpose", purpose,
                     "--library", self.library, "--topics", self.topics)
        rows = list(csv.DictReader(io.StringIO(p.stdout), delimiter="\t"))
        return p, rows

    @staticmethod
    def snapshot(directory):
        return {p.name: p.read_bytes() for p in sorted(directory.iterdir()) if p.is_file()}

    def neutral(self, name, decision):
        """Start, supply and record the neutral fixture whose text selects no topic."""
        p = self.start(name, decision, text=self.NEUTRAL)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        (self.root / name / "case/first.tsv").write_text(self.NEUTRAL_FIRST)
        (self.root / name / "case/tasks.tsv").write_text(self.NEUTRAL_TASKS)
        return self.cli("engineering_workflow.py", "record", self.root / name)

    def test_wh14_unreturned_round_resumes_previous_first(self):
        p = self.start("run1", "R17-WH14")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("REQUESTED 1", p.stdout)
        directory, rows = self.ledger("run1")
        self.assertEqual((rows[0]["state"], rows[0]["lookup_used"]), ("AWAITING_PREVIOUS", "0"))
        self.assertEqual(sorted(path.name for path in directory.glob("r*.tsv")), ["r1.tsv"])
        before = self.snapshot(directory)
        # Same decision_key, r1 has not returned, new version without --why.
        p = self.start("run2", "R17-WH14",
                       text="评估轴承座载荷，做热力仿真对照。工况改为 60 ℃。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("AWAIT_PREVIOUS", p.stdout)
        self.assertNotIn("NO_NEW_BASIS", p.stdout)
        cfg = self.consult("run2")
        self.assertEqual((cfg["state"], cfg["round"]), ("AWAIT_PREVIOUS", "1"))
        self.assertEqual(cfg["key"], self.consult("run1")["key"])
        after = self.snapshot(directory)
        self.assertEqual(after["consult-budget.tsv"], before["consult-budget.tsv"])
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertEqual(self.ledger("run2")[1][0]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(self.ledger("run2")[1][0]["lookup_used"], "0")
        # The read-only diagnostic resumes the prior round first and changes nothing.
        before = self.snapshot(directory)
        out, result = self.advise("run2")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("AWAIT_PREVIOUS", "AWAITING_PREVIOUS", "RESUME_PREVIOUS_FIRST"))
        self.assertEqual(result[0]["transfer"], "NO_TRANSFER")
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertFalse(list((self.root / "run2").glob("lookup-*.txt")))
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        self.assertEqual(self.ledger("run2")[1][0]["lookup_used"], "0")

    def test_basis_unstated_keeps_quota_and_blocks_search(self):
        p = self.start("run1", "R17-BASIS")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = self.reply("run1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.ledger("run1")[1][0]["state"], "ANSWERED")
        before = self.snapshot(self.ledger("run1")[0])
        # A returned round with a new version but no --why is BASIS_UNSTATED.
        p = self.start("run2", "R17-BASIS",
                       text="评估轴承座载荷，做热力仿真对照。工况改为 70 ℃。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        cfg = self.consult("run2")
        self.assertEqual((cfg["state"], cfg["round"]), ("NO_NEW_BASIS_REQUEST", "1"))
        self.assertEqual(self.snapshot(self.ledger("run1")[0]), before)
        self.assertFalse((self.ledger("run1")[0] / "r2.tsv").exists())
        # A library that would match does not get searched for a basis-less request.
        match = self.root / "match-lib"
        match.mkdir()
        (match / "manual.txt").write_text("bearing load deflection constraint support dimensions")
        match_lib = self.root / "match-library.tsv"
        sources.register(match_lib, [(match, "R1", None)])
        topics = self.root / "match-topics.tsv"
        topics.write_text("parameter\tquery\nmissing\tbearing load\n")
        out = self.cli("simulation_research.py", self.root / "run2", "--root", self.evidence,
                       "--revision", "V1", "--branch", "A", "--purpose", "design",
                       "--library", match_lib, "--topics", topics)
        rows = list(csv.DictReader(io.StringIO(out.stdout), delimiter="\t"))
        self.assertEqual(out.returncode, 2)
        self.assertEqual((rows[0]["intake"], rows[0]["prior_receipt"], rows[0]["action"]),
                         ("NO_NEW_BASIS_REQUEST", "BASIS_UNSTATED", "NEED_BASIS_NO_SEARCH"))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(self.ledger("run1")[0]), before)
        self.assertFalse(list((self.root / "run2").glob("lookup-*.txt")))
        # A stated change opens the next round in the same quota (no reset).
        p = self.start("run3", "R17-BASIS", why="new measured load changes the choice",
                       text="评估轴承座载荷，做热力仿真对照。工况改为 90 ℃。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("REQUESTED 2", p.stdout)
        directory, rows = self.ledger("run1")
        self.assertEqual(rows[0]["state"], "ANSWERED")
        self.assertEqual(rows[1]["round"], "2")
        self.assertEqual(rows[1]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(rows[1]["lookup_used"], "0")
        # Reusing the same version and decision spends nothing and opens no round.
        before = self.snapshot(directory)
        p = self.cli("engineering_workflow.py", "start", self.root / "run3-copy",
                     self.root / "order-run3.md", self.root / "simulation-plan.tsv",
                     self.root / "simulation-inputs.tsv", "--decision", "R17-BASIS",
                     "--why", "new measured load changes the choice")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.consult("run3-copy")["state"], "REUSE")
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse((directory / "r3.tsv").exists())
        out, result = self.advise("run3-copy")
        self.assertEqual(out.returncode, 2)
        self.assertEqual(result[0]["intake"], "REUSE")
        self.assertEqual(result[0]["action"], "REVIEW_INTAKE_OR_SEAL")
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(directory), before)

    def real_miss(self, name, decision):
        """Run the normal record path with a task explicitly tied to A / missing."""
        (self.repo / ".git/wf001-consult").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.library, self.repo / ".git/wf001-consult/library.tsv")
        self.topics.write_text("parameter\tquery\nmissing\t观察实际报告\n")
        self.NEUTRAL_FIRST = self.NEUTRAL_FIRST.replace("Bend", "A__missing")
        self.NEUTRAL_TASKS = self.NEUTRAL_TASKS.replace("Bend\tP0\t日常情况", "A__missing\tP0\tcold")
        return self.neutral(name, decision)

    def test_real_search_without_hit_stops_the_same_gap(self):
        p = self.real_miss("run1", "R17-SEARCH")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("local=NO_MATCH", p.stdout)
        directory, rows = self.ledger("run1")
        self.assertEqual((rows[0]["state"], rows[0]["lookup_used"]), ("SEARCHED_NO_NEW", "1"))
        self.assertEqual(rows[0]["history"], "AWAITING_PREVIOUS>SEARCHED_NO_NEW")
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        ticket = directory / "r1.lookup1"
        query = (self.root / "run1/lookup-1-1.txt").read_text().strip()
        self.assertTrue(ticket.is_file())
        self.assertTrue(query.startswith("local "))
        self.assertEqual(ticket.read_text(), hashlib.sha256(query.encode()).hexdigest())
        results = list(csv.DictReader((self.root / "run1/research-1/results.tsv").read_text().splitlines(),
                                      delimiter="\t"))
        self.assertEqual([row["status"] for row in results],
                         ["NO_MATCH", "NO_SAFE_QUERY", "NO_SAFE_QUERY"])
        before = self.snapshot(directory)
        out, result = self.advise("run1")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("REQUESTED", "SEARCHED_NO_NEW", "STOP_SEARCHED_NO_NEW"))
        self.assertEqual(result[0]["transfer"], "NO_TRANSFER")
        self.assertEqual(self.snapshot(directory), before)
        self.assertEqual(len(list((self.root / "run1").glob("lookup-*.txt"))), 1)
        # A new version without --why keeps the real receipt and adds no lookup.
        p = self.start("run2", "R17-SEARCH", text=self.NEUTRAL + "另补一句。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.consult("run2")["state"], "NO_NEW_BASIS_REQUEST")
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse((directory / "r2.tsv").exists())
        out, result = self.advise("run2")
        self.assertEqual((result[0]["prior_receipt"], result[0]["action"]),
                         ("SEARCHED_NO_NEW", "STOP_SEARCHED_NO_NEW"))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(directory), before)
        # With a stated change round 2 opens, while the first receipt and quota stay.
        p = self.start("run3", "R17-SEARCH", why="new observations change the choice",
                       text=self.NEUTRAL + "再补一句。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("REQUESTED 2", p.stdout)
        self.assertTrue((directory / "r2.tsv").is_file())
        self.assertEqual(self.ledger("run1")[1][0]["state"], "SEARCHED_NO_NEW")
        self.assertEqual(self.ledger("run1")[1][1]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(self.ledger("run1")[1][1]["lookup_used"], "0")

    def test_two_lookups_per_round_three_rounds_and_no_reset(self):
        p = self.start("run1", "R17-CAP")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for query, expected in (("q one", "LOOKUP_RESERVED 1/2"),
                                ("q two", "LOOKUP_RESERVED 2/2"),
                                ("q three", "LOOKUP_LIMIT")):
            r = self.lookup("run1", query)
            self.assertIn(expected, r.stdout)
        row = self.ledger("run1")[1][0]
        self.assertEqual((row["state"], row["lookup_used"]), ("QUOTA_EXHAUSTED", "2"))
        self.assertNotIn("NO_NEW_BASIS", row["history"])
        out, result = self.advise("run1")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["prior_receipt"], result[0]["action"]),
                         ("QUOTA_EXHAUSTED", "STOP_QUOTA_EXHAUSTED"))
        self.assertEqual(self.reply("run1").returncode, 0)
        # Round 2: same two-ticket limit; no reset by a new version or folder.
        p = self.start("run2", "R17-CAP", why="new basis for round two",
                       text=self.ORDER + "工况二。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("REQUESTED 2", p.stdout)
        for query, expected in (("r2 one", "LOOKUP_RESERVED 1/2"),
                                ("r2 two", "LOOKUP_RESERVED 2/2"),
                                ("r2 three", "LOOKUP_LIMIT")):
            r = self.lookup("run2", query, i=2)
            self.assertIn(expected, r.stdout)
        self.assertEqual(self.reply("run2", i=2).returncode, 0)
        p = self.start("run3", "R17-CAP", why="new basis for round three",
                       text=self.ORDER + "工况三。")
        self.assertIn("REQUESTED 3", p.stdout)
        self.assertEqual(self.reply("run3", i=3).returncode, 0)
        p = self.start("run4", "R17-CAP", why="a fourth round is not available",
                       text=self.ORDER + "工况四。")
        self.assertIn("ROUND_LIMIT 3", p.stdout)
        self.assertEqual(self.consult("run4")["state"], "ROUND_LIMIT")
        self.assertEqual(self.consult("run4")["round"], "3")
        self.assertFalse((self.ledger("run4")[0] / "r4.tsv").exists())
        self.assertEqual(self.ledger("run4")[1][-1]["state"], "QUOTA_EXHAUSTED")
        out, result = self.advise("run4")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["prior_receipt"], result[0]["action"]),
                         ("QUOTA_EXHAUSTED", "STOP_QUOTA_EXHAUSTED"))
        # A different folder/version/context under the same decision cannot reset it.
        before = self.snapshot(self.ledger("run4")[0])
        p = self.start("run5", "R17-CAP", why="same decision from another folder",
                       text=self.ORDER + "工况五。")
        self.assertIn("ROUND_LIMIT 3", p.stdout)
        self.assertEqual(self.snapshot(self.ledger("run5")[0]), before)
        self.assertFalse((self.ledger("run5")[0] / "r4.tsv").exists())

    def test_legacy_no_new_basis_and_review_original_check(self):
        p = self.start("legacy", "R17-LEGACY")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        directory, rows = self.ledger("legacy")
        # An old ledger row and old intake state named NO_NEW_BASIS are still readable.
        text = (directory / "consult-budget.tsv").read_text().replace("\tAWAITING_PREVIOUS\t", "\tNO_NEW_BASIS\t")
        (directory / "consult-budget.tsv").write_text(text)
        (directory / "consult-budget.tsv").write_text(
            (directory / "consult-budget.tsv").read_text().replace(
                "AWAITING_PREVIOUS\n", "NO_NEW_BASIS\n"))
        cfg = self.root / "legacy/consult.tsv"
        lines = cfg.read_text().splitlines()
        fields = lines[1].split("\t")
        fields[1] = "NO_NEW_BASIS"
        cfg.write_text(lines[0] + "\n" + "\t".join(fields) + "\n")
        import engineering_workflow as wf
        (self.root / "legacy/start.sha256").write_text(wf.manifest(self.root / "legacy"))
        out, result = self.advise("legacy")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("NO_NEW_BASIS", "AWAITING_PREVIOUS", "RESUME_PREVIOUS_FIRST"))
        self.assertNotIn("STOP_SEARCHED_NO_NEW", out.stdout)
        # --review only accepts an existing pinned passage, verified by sha and line.
        doc = self.library_dir / "doc.txt"
        doc.write_text("bearing load passage on line one\nsecond neutral line\n")
        self.library.unlink()
        sources.register(self.library, [(self.library_dir, "R1", None)])
        digest = hashlib.sha256(doc.read_bytes()).hexdigest()
        review = self.root / "review.tsv"
        review.write_text("输入名\t本次查询\t锁定摘要\t文件\t行号\n"
                          f"missing\tbearing load\t{digest}\tdoc.txt\t1–1\n")
        out = self.cli("simulation_research.py", self.root / "legacy", "--root", self.evidence,
                       "--revision", "V1", "--branch", "A", "--purpose", "design",
                       "--library", self.library, "--topics", self.topics, "--review", review)
        rows = list(csv.DictReader(io.StringIO(out.stdout), delimiter="\t"))
        self.assertEqual(out.returncode, 2)
        self.assertEqual(rows[0]["action"], "REVIEW_EXISTING_ONLY")
        self.assertEqual(rows[0]["local_file"], "doc.txt")
        self.assertEqual(rows[0]["sha256"], digest)
        self.assertEqual(rows[0]["lines"], "1-1")
        self.assertEqual(rows[0]["transfer"], "NO_TRANSFER")
        self.assertFalse(list((self.root / "legacy").glob("lookup-*.txt")))


if __name__ == "__main__":
    unittest.main()
