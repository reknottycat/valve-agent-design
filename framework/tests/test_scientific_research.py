"""Public rule and lookup regressions, using the actual WF tools in a disposable git ledger."""
import contextlib
import csv
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework/tools"))
import scientific_research as sr

DEMO = ROOT / "research/wf-001/entry"
WF = sr.wf


class Research(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.repo = self.work / "repo"
        for path in (*WF.CORE, *WF.EXTRA):
            (self.repo/path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/path, self.repo/path)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        root = patch.object(WF, "ROOT", self.repo)
        root.start()
        self.addCleanup(root.stop)
        self.folder = self.work / "study"
        self.ref = self.work / "law.txt"
        self.ref.write_text("Design screen <2\nstatus clear\n")
        self.sha = WF.digest(self.ref.read_bytes())
        self.criteria = self.work / "rules.tsv"
        self.inputs = self.work / "evidence.tsv"
        self.index = self.work / "index.tsv"
        self.rule = ["Upper", "Bend", "bench", "revA", "dry", "limit", "1", "<", "2",
                     "author", "project", "stop", self.ref.name, self.sha, "Design screen <2",
                     "rationale", "alternative", "counterevidence", "self"]
        self.request = ["Basis", "Bend", "bench", "revA", "dry", "formula", "search",
                        self.ref.name, self.sha, "Design screen", "could change support choice"]

    def table(self, path, header, rows):
        path.write_text("\t".join(header.split()) + "\n" + "".join("\t".join(r)+"\n" for r in rows))

    def start(self, rules=None, requests=None, mode="auto", decision="public-test"):
        self.table(self.criteria, sr.RULES, rules or [self.rule])
        self.table(self.index, sr.INDEX, requests or [self.request])
        with contextlib.redirect_stdout(io.StringIO()):
            order = self.work/"order.md"
            order.write_text(("本次关闭额外咨询。\n" if mode=="off" else "")+(DEMO/"change.md").read_text())
            WF.intake(self.folder, order, [self.criteria, self.index, self.ref],
                      mode, decision, "")
            for f in ("first.tsv", "tasks.tsv"):
                shutil.copyfile(DEMO/"records"/f, self.folder/"case"/f)
            WF.advance(self.folder, False, None)

    def sample(self, raw="limit 2\n", revision="revA", unit="1"):
        evidence = self.work / "observation.txt"
        evidence.write_text(raw)
        lines = [["a", r["id"], "bench", revision, "dry", r["metric"], unit,
                  evidence.name, WF.digest(evidence.read_bytes())]
                 for r in sr.rows(self.criteria.read_text(), sr.RULES)]
        self.table(self.inputs, sr.READINGS, lines)

    def review(self):
        return sr.review(self.folder, self.criteria, self.inputs, self.work)

    def lookup(self, key, search, **opts):
        return sr.lookup(self.folder, self.index, key, self.work, 1, search=search, **opts)

    def ledger(self):
        key = WF.consult.info(self.folder)["key"]
        directory = self.repo / ".git/wf001-consult" / key
        rows = list(csv.DictReader((directory / "consult-budget.tsv").read_text().splitlines(),
                                   delimiter="\t"))
        return directory, rows

    def test_intake_locates_only_supplied_evidence_without_retrieval(self):
        self.start(requests=[["prior",*self.request[1:6],"covered",*self.request[7:]],
                             ["bench",*self.request[1:5],"measurement","measured_only","-","-","-","check"]])
        plan = (self.folder/"instructions.md").read_text()
        for marker in ["REUSE_EVIDENCE", "NEEDS_MEASUREMENT", "LOCATED_SELF", "NO_TRANSFER"]:
            self.assertIn(marker, plan)
        self.assertFalse(list(self.folder.glob("lookup-*.txt")))
        raw = self.criteria.read_bytes()
        self.assertIn("MISSING_ATTACHMENT", sr.plan([(self.criteria, raw)])[0])
        self.assertIn("SOURCE_DRIFT", sr.plan([(self.criteria, raw), (self.ref, b"drift")])[0])
        self.assertIn("UNSOURCED_HYPOTHESIS", sr.plan([])[0])

    def test_non_strict_unicode_limit_does_not_admit_a_strict_rule(self):
        self.ref.write_text("Documented spread ≤2%")
        for op, status in [("<=", "LOCATED_SELF"), ("<", "LIMIT_NOT_IN_ANCHOR")]:
            item = dict(zip(sr.RULES.split(), self.rule))
            item.update(op=op, unit="%", sha256=WF.digest(self.ref.read_bytes()), anchor="Documented spread ≤2%")
            if op == "<=":
                self.assertEqual(sr.criterion(self.work, item), status)
            else:
                with self.assertRaisesRegex(ValueError, status):
                    sr.criterion(self.work, item)

    def test_strict_boundary_exact_and_malformed(self):
        self.start()
        for val, result in [("2", "STOP"), ("2.000000000000000001", "STOP"),
                            ("1.999999999999999999", "WITHIN_RULE"), ("NaN", "BLOCKED"),
                            ("infinity", "BLOCKED"), ("2\nlimit 1", "BLOCKED")]:
            self.sample("limit " + val)
            row = self.review()[0]
            self.assertEqual(row[7], result)
            self.assertEqual(row[-1], "NO_TRANSFER")
            self.assertIn("Seat", row[3])
            self.assertNotIn("Place", row[3])

    def test_authority_citation_and_missing_origin(self):
        def rule(key, **overrides):
            return [overrides.get(k, key if k == "id" else v)
                    for k, v in zip(sr.RULES.split(), self.rule)]
        self.start([rule("Fake", kind="software", effect="required"),
                    rule("Assumed", source="-", sha256="-", anchor="-"),
                    rule("Conflict", review="conflict"), rule("Relaxed", op="<="),
                    rule("Warn", kind="software", effect="warning"),
                    rule("Qual", op="is", metric="state", anchor="status clear", limit="clear")])
        self.sample("limit 2\nstate clear\n")
        records = {r[1]: r for r in self.review()}
        self.assertEqual(records["Fake"][5], "UNSUPPORTED_EXTERNAL_MANDATE")
        self.assertEqual(records["Assumed"][5:8], ("UNSOURCED_HYPOTHESIS", "BREACHED", "STOP"))
        self.assertEqual(records["Conflict"][7], "BLOCKED")
        self.assertEqual(records["Relaxed"][5], "LIMIT_NOT_IN_ANCHOR")
        self.assertEqual(records["Warn"][7], "WARN")
        self.assertEqual(records["Qual"][7], "WITHIN_RULE")
        self.sample("limit 1\nstate missing\n")
        results = {r[1]: r for r in self.review()}
        self.assertEqual(results["Assumed"][7], "BLOCKED")
        self.assertEqual(results["Qual"][7], "STOP")
        self.sample("limit 1\nstate ?\n")
        self.assertEqual(self.review()[-1][7], "BLOCKED")

    def test_frozen_identity_and_conditions(self):
        self.start(mode="off")
        self.sample(revision="revB")
        self.assertEqual(self.review()[0][5], "MISMATCH_revision")
        self.sample(unit="mm")
        self.assertEqual(self.review()[0][5], "MISMATCH_unit")
        self.sample()
        (self.work / "observation.txt").write_text("limit 1")
        self.assertEqual(self.review()[0][7], "BLOCKED")
        self.sample()
        self.ref.write_text("Design screen <4")
        self.assertEqual(self.review()[0][7], "BLOCKED")
        self.criteria.write_text(self.criteria.read_text().replace("<2", "<4"))
        with self.assertRaisesRegex(ValueError, "NOT_FROZEN_INPUT"):
            self.review()

    def test_skip_paths_and_shared_budget(self):
        cards = [self.request]
        states = {"covered": "REUSE_EVIDENCE", "measured_only": "NEEDS_MEASUREMENT",
                  "conflict": "BLOCKED_CONFLICT", "no_change": "NO_DECISION_CHANGE"}
        for state in states:
            cards.append([state, *self.request[1:6], state, *self.request[7:]])
        for word in ("status clear", "another phrase"):
            cards.append([word, *self.request[1:9], word, self.request[-1]])
        self.start(requests=cards)
        search = Mock(side_effect=sr.local_search)
        for state, result in states.items():
            self.assertEqual(self.lookup(state, search)[0], result)
        search.assert_not_called()
        self.assertFalse(list(self.folder.glob("lookup-*.txt")))
        with contextlib.redirect_stderr(io.StringIO()) as log:
            result, citation = self.lookup("Basis", search, consult="off")
        self.assertIn("UNAUTHORIZED_OFF_IGNORED", log.getvalue())
        self.assertEqual(result, "CANDIDATE")
        self.assertEqual(citation[4:7], (self.sha, 1, "Design screen <2"))
        self.assertEqual(self.lookup("Basis", search)[0], "REUSE_LOOKUP")
        self.assertEqual(self.lookup("status clear", search)[0], "CANDIDATE")
        self.assertEqual(self.lookup("another phrase", search)[0], "LOOKUP_LIMIT")
        self.assertEqual(search.call_count, 2)
        self.assertEqual(len(list(self.folder.glob("lookup-*.txt"))), 2)

    def test_conflicting_duplicate_and_prior_receipt_are_not_a_pass(self):
        self.start()
        self.sample()
        with self.inputs.open("a") as out:
            out.write(self.inputs.read_text().splitlines()[1] + "\n")
        with self.assertRaisesRegex(ValueError, "CONFLICT_OR_UNKNOWN_READING"):
            self.review()
        self.ref.write_text("changed")
        spy = Mock()
        with self.assertRaisesRegex(ValueError, "SOURCE_DRIFT"):
            self.lookup("Basis", spy)
        spy.assert_not_called()
        with contextlib.redirect_stdout(io.StringIO()):
            status = sr.main(["lookup", str(self.folder), str(self.work), str(self.index),
                              "Basis", "--round", "1"])
        self.assertEqual(status, 2)

    def test_off_skips_optional_dependency_and_missing_source(self):
        self.start(mode="off")
        self.ref.unlink()
        self.index.unlink()
        spy = Mock()
        self.assertEqual(self.lookup("Basis", spy, consult="auto")[0], "NOT_CONSULTED")
        spy.assert_not_called()

    def test_provider_cannot_substitute_an_unrelated_line(self):
        self.start()
        with self.assertRaisesRegex(ValueError, "INVALID_CITATION"):
            self.lookup("Basis", lambda text, term: 2)
        self.assertEqual(self.lookup("Basis", Mock())[0], "REUSE_LOOKUP")

    def test_no_unpinned_formula_inventory(self):
        with self.assertRaises(ValueError):
            sr.inventory(self.work)

    def test_lookup_consumes_reservation_and_verifies_original_and_line(self):
        cards = [self.request,
                 ["status clear", *self.request[1:9], "status clear", self.request[-1]],
                 ["another phrase", *self.request[1:9], "another phrase", self.request[-1]]]
        self.start(requests=cards)
        directory, rows = self.ledger()
        self.assertEqual((rows[0]["state"], rows[0]["lookup_used"]), ("AWAITING_PREVIOUS", "0"))
        search = Mock(side_effect=sr.local_search)
        state, citation = self.lookup("Basis", search)
        self.assertEqual(state, "CANDIDATE")
        self.assertEqual(search.call_count, 1)
        # The real-search entry consumed LOOKUP_RESERVED and verified the locked
        # original sha and the 1-based line before returning the candidate lead.
        ticket = directory / "r1.lookup1"
        query = (self.folder / "lookup-1-1.txt").read_text().strip()
        self.assertTrue(ticket.is_file())
        self.assertEqual(ticket.read_text(), WF.digest(query.encode()))
        self.assertEqual(citation[4:7], (self.sha, 1, "Design screen <2"))
        self.assertTrue(citation[-1].startswith("LOOKUP_RESERVED "))
        rows = self.ledger()[1]
        self.assertEqual((rows[0]["state"], rows[0]["lookup_used"]), ("AWAITING_PREVIOUS", "1"))
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        # Re-asking the same query is REUSE_LOOKUP: no search, no new ticket and
        # never SEARCHED_NO_NEW.
        state, fields = self.lookup("Basis", search)
        self.assertEqual((state, fields), ("REUSE_LOOKUP", ()))
        self.assertEqual(search.call_count, 1)
        self.assertEqual(self.ledger()[1][0]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(self.ledger()[1][0]["lookup_used"], "1")
        # The second distinct query consumes the last ticket; the third is
        # LOOKUP_LIMIT, filed as QUOTA_EXHAUSTED rather than no-new.
        self.assertEqual(self.lookup("status clear", search)[0], "CANDIDATE")
        self.assertEqual(self.lookup("another phrase", search)[0], "LOOKUP_LIMIT")
        row = self.ledger()[1][0]
        self.assertEqual((row["state"], row["lookup_used"]), ("QUOTA_EXHAUSTED", "2"))
        self.assertNotIn("NO_NEW_BASIS", row["history"])

    def test_lookup_failure_and_closed_mode_never_write_searched_no_new(self):
        self.start()
        directory, rows = self.ledger()
        self.ref.write_text("changed")
        spy = Mock()
        with self.assertRaisesRegex(ValueError, "SOURCE_DRIFT"):
            self.lookup("Basis", spy)
        spy.assert_not_called()
        rows = self.ledger()[1]
        self.assertEqual((rows[0]["state"], rows[0]["lookup_used"]), ("AWAITING_PREVIOUS", "1"))
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        # The booked query is not retried automatically; re-asking is REUSE_LOOKUP.
        self.ref.write_text("Design screen <2\nstatus clear\n")
        self.assertEqual(self.lookup("Basis", spy)[0], "REUSE_LOOKUP")
        spy.assert_not_called()
        self.assertEqual(self.ledger()[1][0]["state"], "AWAITING_PREVIOUS")
        # A wrong or missing line is rejected, never filed as a hit or no-new.
        self.folder = self.work / "badline"
        self.start(decision="badline")
        with self.assertRaisesRegex(ValueError, "INVALID_CITATION"):
            self.lookup("Basis", lambda text, term: 2)
        self.assertEqual(self.ledger()[1][0]["state"], "AWAITING_PREVIOUS")
        self.assertNotIn("NO_NEW_BASIS", (self.ledger()[0] / "consult-budget.tsv").read_text())
        # A non-REQUESTED intake returns its state and reserves no lookup.
        self.folder = self.work / "not-requested"
        self.start(decision="not-requested")
        cfg = self.folder / "consult.tsv"
        lines = cfg.read_text().splitlines()
        fields = lines[1].split("\t")
        fields[1] = "NO_NEW_BASIS_REQUEST"
        cfg.write_text(lines[0] + "\n" + "\t".join(fields) + "\n")
        (self.folder / "start.sha256").write_text(WF.manifest(self.folder))
        self.assertEqual(self.lookup("Basis", Mock())[0], "NO_NEW_BASIS_REQUEST")
        self.assertFalse(list(self.folder.glob("lookup-*.txt")))
        self.assertEqual(self.ledger()[1][0]["lookup_used"], "0")
        # Mode off is NOT_CONSULTED and books no ticket.
        self.folder = self.work / "off"
        self.start(mode="off", decision="off")
        self.assertEqual(self.lookup("Basis", Mock())[0], "NOT_CONSULTED")
        self.assertFalse(list(self.folder.glob("lookup-*.txt")))
        key = WF.consult.info(self.folder)["key"]
        self.assertFalse((self.repo / ".git/wf001-consult" / key).exists())


if __name__ == "__main__":
    unittest.main()
