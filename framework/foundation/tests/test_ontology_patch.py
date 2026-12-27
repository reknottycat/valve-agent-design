"""Synthetic, isolated release tests. Stub registration/signatures only for simulated success."""
import copy
import json
import subprocess
import sys
import unittest
from datetime import date
from unittest import mock

import test_knowledge_promotion as base
import knowledge_fixture as fixture
import ontology_patch as ontology
import promotion as promo
import task_ledger as tl


class OntologyTests(unittest.TestCase):
    def setUp(self):
        self.data = base.KnowledgePromotionTests()
        self.addCleanup(self.data.doCleanups)
        self.data.setUp()
        self.root, self.conn = self.data.root, self.data.conn
        self.attempt = 0

    def proposal(self, key="port.one", items=None, reviewer="independent-reviewer", **changes):
        self.attempt += 1
        task = "SIM-E2-REQ-001"
        delta = self.data.delta(items=items or [self.data.official_item(canonical_key=key, **changes)],
                                source_run=f"{task}#R{self.attempt}", test_only=False, usage="STUDY")
        pid = self.data.propose(delta, allow_synthetic=False)["proposal_id"]
        self.data.approve(pid, reviewer=reviewer, review_ref=f"review-{self.attempt}")
        return promo.project_internal(self.conn)["proposals"][pid]

    def apply(self, proposal):
        return promo.apply_proposal(self.conn, proposal["proposal_id"], self.root)

    def denied(self, proposal, reason):
        before = promo.load_events(self.conn)
        with self.assertRaisesRegex(ValueError, reason):
            self.apply(proposal)
        self.assertEqual(before, promo.load_events(self.conn))

    def prepare(self, proposal, **overrides):
        patch = fixture.patch_for(self.root, proposal)
        patch["reopen"] = overrides.pop("reopen", [])
        patch["changes"]["KN-040"].update(overrides)
        fixture.finish(self.root, proposal, patch)
        return fixture.findings(self.root, self.conn, proposal)

    def publish(self, proposal, **overrides):
        with fixture.site(self.prepare(proposal, **overrides), proposal):
            self.assertEqual(self.apply(proposal)["status"], "APPLIED")
        return promo.project_internal(self.conn)

    def test_started_failed_review_and_reopened_runs_do_not_publish(self):
        for stage, error in [("FAIL", "RUN_NOT_SUCCESSFUL"), ("REVIEW", "TASK_NOT_ACCEPTED"),
                             ("OPEN", "RUN_NOT_SUCCESSFUL")]:
            with self.subTest(stage=stage):
                p = self.proposal()
                if stage == "OPEN":
                    ledger = tl.connect(self.root / "tasks.sqlite")
                    self.addCleanup(ledger.close)
                    tl.set_task_state(ledger, p["source_task"], "DONE")
                fixture.finish(self.root, p, fixture.patch_for(self.root, p), stage)
                self.denied(p, error)

    def test_replayed_receipt_after_new_attempt_or_edited_patch(self):
        p = self.proposal()
        path = self.prepare(p)
        file = path.parent / "ontology-patch.json"
        original = file.read_text()
        with fixture.site(path, p):
            file.write_text(original.replace("Connector", "Other"))
            self.denied(p, "RUN_PATCH_MISMATCH")
            file.write_text(original)
            ledger = tl.connect(self.root / "tasks.sqlite")
            self.addCleanup(ledger.close)
            tl.set_task_state(ledger, p["source_task"], "READY")
            tl.start_run(ledger, p["source_task"], "KNOWLEDGE_WORKER", "fixture")
            self.denied(p, "RUN_NOT_SUCCESSFUL")

    def test_cli_missing_authority_and_stale_review(self):
        p = self.proposal()
        path = self.prepare(p)
        cmd = [sys.executable, "-IB", promo.__file__, "--db", str(self.data.db)]
        args = ["--proposal", p["proposal_id"], "--root", str(self.root)]
        binding = subprocess.run(cmd + ["binding"] + args, capture_output=True, text=True, check=True)
        digest = json.loads(binding.stdout)["binding_sha"]
        self.assertIn(digest, path.read_text())
        result = subprocess.run(cmd + ["apply"] + args, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("KB_SITE_DENIED", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        with fixture.site(path, p):
            original = path.read_text()
            path.write_text(original.replace(digest, "0" * 64))
            self.denied(p, "KB_STALE_REVIEW")
            path.write_text(original.replace("Fixture:", "Edited:"))
            self.denied(p, "KB_TICKET_STALE")

    def test_self_review_missing_or_invalid_signature(self):
        p = self.proposal(reviewer="researcher")
        path = self.prepare(p)
        with fixture.site(path, p):
            self.denied(p, "KB_SELF_REVIEW")
        p = self.proposal()
        path = self.prepare(p)
        with fixture.site(path, p) as external:
            external["verify_signature"].side_effect = ValueError("bad signature")
            self.denied(p, "KB_SITE_DENIED")
        with mock.patch.object(fixture.ev, "policy", return_value={}):
            self.denied(p, "KB_TICKET_STALE")

    def test_each_finding_required_even_when_all_digests_match(self):
        p = self.proposal(items=[self.data.official_item("KN-040", "port.one"),
                                 self.data.official_item("KN-041", "port.two")])
        path = self.prepare(p)
        lines = path.read_text().splitlines(keepends=True)
        for suffix, error in [("", "COVERAGE"), (lines[1], "STALE_REVIEW"),
                              (lines[2].replace("ACCEPT", "REJECT"), "SEMANTIC_DISAGREEMENT")]:
            path.write_text("".join(lines[:2]) + suffix)
            with fixture.site(path, p):
                self.denied(p, error)

    def test_semantic_counterexamples_with_valid_source_and_run(self):
        # Synthetic independent readings are fixed in the test, never inferred from a digest.
        cases = [
            ("negation", "A shall not open.", "A shall open.", "A must stay closed."),
            ("exception", "All except X.", "X is included.", "X is excluded."),
            ("page break OCR", "page 1: B limit 0.25\npage 2: MPa", "B 25 Pa", "B 0.25 MPa"),
            ("object", "Limit for A only.", "Limit for B", "Limit for A"),
            ("homonym", "Port is a connector, not a city.", "Port is a city", "Port is a connector"),
            ("edition", "R1 = 5; R2 = 6.", "R2 uses 5", "R2 uses 6"),
        ]
        for label, raw, claim, reading in cases:
            with self.subTest(case=label):
                src = self.data.source(self.data.write_evidence("raw.txt", raw.encode()), "OFFICIAL_TEXT")
                if "\n" in raw:
                    src["locator"] = "L1-L2"
                p = self.proposal(claim=claim, sources=[src])
                path = self.prepare(p)
                path.write_text(path.read_text().replace(claim, reading))
                with fixture.site(path, p):
                    self.denied(p, "KB_SEMANTIC_DISAGREEMENT")

    def test_misaligned_sources_wrong_scope_duplicate_or_orphan_relations(self):
        p = self.proposal(items=[self.data.official_item("KN-040", "port.one"),
                                 self.data.official_item("KN-041", "port.two")])
        original = fixture.patch_for(self.root, p)
        errors = [
            ("PATCH_SOURCE", dict(version="2025")), ("PATCH_SOURCE", dict(source_id="other")),
            ("PATCH_SOURCE", dict(locator="L2")), ("PATCH_QUOTE", dict(quote="Absent text")),
            ("PATCH_SCOPE", dict(scope="other")), ("PATCH_ORPHAN", dict(object="term.absent")),
            ("PATCH_RELATION", dict(predicate="GUESS")), ("PATCH_STALE_DEPENDENCY", dict(depends_on={"other": "x"})),
            ("PATCH_IMPACT", dict(reopen=["unrelated"])), ("PATCH_DUPLICATE", dict(subject="port.two")),
        ]
        for reason, edit in errors:
            with self.subTest(edit=edit):
                patch = copy.deepcopy(original)
                change = patch["changes"]["KN-040"]
                if edit.keys() <= change["citations"][0].keys():
                    change["citations"][0].update(edit)
                elif "reopen" in edit:
                    patch.update(edit)
                else:
                    change.update(edit)
                if "subject" in edit:
                    patch["entities"].pop("port.one")
                with self.assertRaisesRegex(ValueError, reason):
                    ontology.validate(patch, p, promo.project_internal(self.conn), self.root, promo.utc_today())

    def test_no_deferred_commit_or_catalog_as_standard(self):
        p = self.proposal()
        self.conn.execute("BEGIN")
        try:
            self.denied(p, "APPLY_REQUIRES_OWN_TRANSACTION")
        finally:
            self.conn.rollback()
        item = copy.deepcopy(p["delta"]["items"][0])
        item["authority"] = "STANDARD"
        item["sources"][0]["source_type"] = "OFFICIAL_CATALOG"
        with self.assertRaisesRegex(ValueError, "AUTHORITY_ORIGINAL_REQUIRED"):
            ontology.check_citations(self.root, item, [])

    def test_reverted_digest_does_not_revalidate_an_old_dependency_or_wrong_withdrawal(self):
        first = self.publish(self.proposal("term.a"))
        original = first["items"]["term.a"]
        self.publish(self.proposal("term.a", claim="Changed", proposed_action="SUPERSEDE"))
        state = self.publish(self.proposal("term.a", proposed_action="SUPERSEDE"))
        self.assertEqual(state["items"]["term.a"]["digest"], original["digest"])
        self.assertEqual(state["items"]["term.a"]["version"], 3)
        p = self.proposal("term.b")
        patch = fixture.patch_for(self.root, p)
        patch["changes"]["KN-040"]["depends_on"] = {"term.a": {"version": 1, "digest": original["digest"]}}
        fixture.finish(self.root, p, patch)
        self.denied(p, "PATCH_STALE_DEPENDENCY")
        p = self.proposal("term.a", claim="withdraw", proposed_action="SUPERSEDE")
        patch = fixture.patch_for(self.root, p)
        patch["changes"]["KN-040"].update(op="WITHDRAW", predicate="PART_OF")
        fixture.finish(self.root, p, patch)
        self.denied(p, "PATCH_WITHDRAW_TARGET")

    def test_source_conflict_and_role_downgrade(self):
        a = self.data.official_item("KN-040", "port.one")
        b = self.data.official_item("KN-041", "port.two")
        b["sources"][0]["version"] = "old"
        p = self.proposal(items=[a, b])
        fixture.finish(self.root, p, fixture.patch_for(self.root, p))
        self.denied(p, "PATCH_SOURCE_CONFLICT")
        item = self.data.official_item(authority="STANDARD", confidence=95)
        task = p["source_task"]
        d = self.data.delta(items=[item], test_only=False, usage="STUDY", source_run=task+"#R2")
        pid = self.data.propose(d, allow_synthetic=False)["proposal_id"]
        self.data.approve(pid, reviewer="human-approver", role="HUMAN_APPROVER", review_ref="human")
        with fixture.ready(self.root, self.conn, pid):
            promo.apply_proposal(self.conn, pid, self.root)
        replacement = self.data.official_item(claim="withdraw", proposed_action="SUPERSEDE")
        d = self.data.delta(items=[replacement], test_only=False, usage="STUDY", source_run=task+"#R3")
        result = self.data.propose(d, allow_synthetic=False)
        self.assertEqual(result["required_review_role"], "HUMAN_APPROVER")
        with self.assertRaisesRegex(ValueError, "HUMAN_APPROVER_REQUIRED"):
            self.data.approve(result["proposal_id"])

    def test_unchanged_stale_consumer_rebinds_only_after_review(self):
        state = self.publish(self.proposal("term.a"))
        ref = {k: state["items"]["term.a"][k] for k in ("version", "digest")}
        state = self.publish(self.proposal("term.b"), depends_on={"term.a": ref})
        b = state["items"]["term.b"]
        state = self.publish(self.proposal("term.a", proposed_action="SUPERSEDE", claim="Updated"),
                             reopen=["term.b"])
        self.assertEqual(state["items"]["term.b"]["status"], "STALE")
        stale = self.proposal("term.b", proposed_action="SUPERSEDE")
        patch = fixture.patch_for(self.root, stale)
        patch["changes"]["KN-040"]["depends_on"] = {"term.a": ref}
        fixture.finish(self.root, stale, patch)
        self.denied(stale, "PATCH_STALE_DEPENDENCY")
        updated = {k: state["items"]["term.a"][k] for k in ("version", "digest")}
        state = self.publish(self.proposal("term.b", proposed_action="SUPERSEDE"),
                             depends_on={"term.a": updated})
        current = {r["canonical_key"]: r for r in promo.current_store(state)["items"]}
        self.assertEqual(current["term.b"]["version"], 2)
        self.assertEqual(current["term.b"]["digest"], b["digest"])
        self.assertEqual(state["edges"]["term.b"]["depends_on"]["term.a"], updated)
        same = self.data.official_item(canonical_key="term.b", proposed_action="SUPERSEDE")
        self.assertEqual(self.data.propose(self.data.delta(items=[same], test_only=False,
                                                          usage="STUDY"))["status"], "NO_CHANGE")

    def test_only_transitive_consumers_reopen_withdrawal_and_expiry(self):
        state = self.publish(self.proposal("term.a", recheck_after="2098-01-01"))
        for parent, child in [("term.a", "term.b"), ("term.b", "term.c")]:
            ref = {k: state["items"][parent][k] for k in ("version", "digest")}
            state = self.publish(self.proposal(child, recheck_after="2099-01-01"), depends_on={parent: ref})
        state = self.publish(self.proposal("term.control", recheck_after="2099-01-01"))
        self.assertEqual(ontology.unavailable(state, date(2098, 1, 1)), {"term.a", "term.b", "term.c"})
        change = self.proposal("term.a", claim="Replacement", proposed_action="SUPERSEDE")
        state = self.publish(change, reopen=["term.b", "term.c"])
        self.assertEqual([i["canonical_key"] for i in promo.current_store(state)["items"]],
                         ["term.a", "term.control"])
        self.assertEqual(state["items"]["term.a"]["version"], 2)
        withdrawal = self.proposal("term.a", claim="Withdrawal notice", proposed_action="SUPERSEDE")
        state = self.publish(withdrawal, op="WITHDRAW", reopen=["term.b", "term.c"])
        self.assertEqual(state["items"]["term.a"]["status"], "WITHDRAWN")
        self.assertEqual(len(state["versions"]["term.a"]), 3)
        self.assertEqual([i["canonical_key"] for i in promo.current_store(state)["items"]], ["term.control"])
