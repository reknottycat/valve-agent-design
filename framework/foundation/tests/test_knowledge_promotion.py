"""Tests for knowledge deltas, append-only promotion and review gates."""
import contextlib
import copy
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "knowledge"))
sys.path.insert(0, str(ROOT / "workflow"))

import knowledge_schema as ks
import promotion as promo
import task_ledger as tl
import knowledge_fixture as fixture


class KnowledgePromotionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = self.root / "promotion.sqlite"
        self.conn = promo.connect(self.db)
        self.addCleanup(self.conn.close)
        self.evidence_1 = self.write_evidence("evidence/pack-01.md", b"synthetic pack one\n")
        self.evidence_2 = self.write_evidence("evidence/pack-02.md", b"synthetic pack two\n")
        self.policy = ks.load_policy()

    def write_evidence(self, rel_path, content):
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return rel_path, hashlib.sha256(content).hexdigest()

    def source(self, evidence, source_type="SYNTHETIC_TEST", version="2026-12-24"):
        rel_path, digest = evidence
        return {
            "source_id": "SIM-PACK-01",
            "source_type": source_type,
            "locator": "L1",
            "version": version,
            "evidence_path": rel_path,
            "sha256": digest,
            "retrieved_at": "2026-12-24",
        }

    def item(self, item_id="KN-001", **overrides):
        result = {
            "id": item_id,
            "canonical_key": "sim.data_foundation.route",
            "layer": "METHOD",
            "claim": "Use a typed evidence graph for the synthetic data foundation.",
            "scope": "SIM-10 synthetic product v0.1",
            "sources": [self.source(self.evidence_1)],
            "search_rounds": 2,
            "confidence": 72,
            "confidence_basis": "Synthetic constraint-capability comparison only.",
            "evidence_status": "VERIFIED",
            "authority": "STUDY",
            "recheck_trigger": "SIM-PACK-01/02 revision or new synthetic evidence",
            "last_checked": "2026-12-24",
            "recheck_after": "2027-06-30",
            "proposed_action": "ADD",
        }
        result.update(overrides)
        return result

    def delta(self, items=None, delta_id="KD-SIM-20261224-001", **overrides):
        result = {
            "schema": ks.DELTA_SCHEMA_ID,
            "delta_id": delta_id,
            "project_id": "SIM",
            "iteration_id": "IT-SIM-20261224-01",
            "source_task": "SIM-E2-REQ-001",
            "source_run": "SIM-E2-REQ-001#R1",
            "created_at": "2026-12-24T02:00:00+00:00",
            "usage": "TEST_ONLY",
            "test_only": True,
            "items": items if items is not None else [self.item()],
        }
        result.update(overrides)
        return result

    def policy_with(self, **overrides):
        policy = copy.deepcopy(self.policy)
        for key, value in overrides.items():
            if key == "min_confidence":
                policy["min_confidence_by_authority"].update(value)
            else:
                policy[key] = value
        return policy

    def official_item(self, item_id="KN-040", canonical_key="std.example.official", **overrides):
        defaults = {
            "authority": "STUDY",
            "confidence": 72,
            "sources": [self.source(self.evidence_2, source_type="OFFICIAL_TEXT", version="2026")],
        }
        defaults.update(overrides)
        return self.item(item_id=item_id, canonical_key=canonical_key, **defaults)

    def propose(self, delta, *, allow_synthetic=True, proposed_by="worker-agent", ledger_path=None,
                policy=None):
        return promo.propose_delta(
            self.conn, delta, self.root, proposed_by,
            policy=policy if policy is not None else self.policy,
            allow_synthetic=allow_synthetic, ledger_path=ledger_path,
        )

    def approve(self, proposal_id, *, reviewer="independent-reviewer", role="INDEPENDENT_REVIEWER",
                decision="APPROVE", policy=None, review_ref=""):
        return promo.review_proposal(
            self.conn, proposal_id, reviewer, decision, "Reviewed synthetic evidence and scope.",
            role=role, review_ref=review_ref, policy=policy if policy is not None else self.policy,
        )

    def promote(self, delta, *, allow_synthetic=True):
        proposed = self.propose(delta, allow_synthetic=allow_synthetic)
        self.assertEqual(proposed["status"], "PENDING_REVIEW")
        self.approve(proposed["proposal_id"])
        applied = promo.apply_proposal(
            self.conn, proposed["proposal_id"], self.root, policy=self.policy
        )
        return proposed, applied

    def test_delta_structure_and_evidence_validation(self):
        delta = self.delta()
        errors, warnings = ks.validate_delta(delta, self.root, self.policy, allow_synthetic=True)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

        bad_sha = copy.deepcopy(delta)
        bad_sha["items"][0]["sources"][0]["sha256"] = "0" * 64
        errors, _ = ks.validate_delta(bad_sha, self.root, self.policy, allow_synthetic=True)
        self.assertTrue(any(error.startswith("EVIDENCE_SHA256") for error in errors))

        bad_path = copy.deepcopy(delta)
        bad_path["items"][0]["sources"][0]["evidence_path"] = "../outside.txt"
        errors, _ = ks.validate_delta(bad_path, self.root, self.policy, allow_synthetic=True)
        self.assertTrue(any("BAD_EVIDENCE_PATH" in error for error in errors))

        bad_rounds = copy.deepcopy(delta)
        bad_rounds["items"][0]["search_rounds"] = 1
        errors, _ = ks.validate_delta(bad_rounds, self.root, self.policy, allow_synthetic=True)
        self.assertTrue(any("BAD_SEARCH_ROUNDS" in error for error in errors))

        duplicate = copy.deepcopy(delta)
        duplicate["items"].append(self.item("KN-002"))
        errors, _ = ks.validate_delta(duplicate, self.root, self.policy, allow_synthetic=True)
        self.assertTrue(any("DUPLICATE_CANONICAL_KEY" in error for error in errors))

        _, warnings = ks.validate_delta(delta, self.root, self.policy, allow_synthetic=False)
        self.assertTrue(any("SYNTHETIC_EVIDENCE requires --allow-synthetic" in item for item in warnings))

    def test_independent_review_and_tamper_guard(self):
        delta = self.delta()
        proposed = self.propose(delta)
        proposal_id = proposed["proposal_id"]
        self.assertEqual(proposed["status"], "PENDING_REVIEW")
        self.assertEqual(proposed["required_review_role"], "INDEPENDENT_REVIEWER")

        with self.assertRaisesRegex(ValueError, "SELF_REVIEW_FORBIDDEN"):
            promo.review_proposal(
                self.conn, proposal_id, "worker-agent", "APPROVE", "self review",
                role="INDEPENDENT_REVIEWER", policy=self.policy,
            )
        held = self.approve(proposal_id, decision="HOLD")
        self.assertEqual(held["status"], "HOLD")
        reviewed = self.approve(proposal_id)
        self.assertEqual(reviewed["status"], "APPROVED")

        (self.root / self.evidence_1[0]).write_bytes(b"tampered after review\n")
        with self.assertRaisesRegex(ValueError, "APPLY_VALIDATION_FAILED"):
            promo.apply_proposal(self.conn, proposal_id, self.root, policy=self.policy)
        self.assertEqual(promo.project_internal(self.conn)["items"], {})

        (self.root / self.evidence_1[0]).write_bytes(b"synthetic pack one\n")
        applied = promo.apply_proposal(self.conn, proposal_id, self.root, policy=self.policy)
        self.assertEqual(applied["status"], "APPLIED")
        self.assertEqual(applied["store_revision"], 1)
        self.assertEqual(applied["committed"][0]["version"], 1)
        state = promo.project_internal(self.conn)
        current = promo.current_store(state)
        self.assertEqual(len(current["items"]), 1)
        self.assertTrue(current["items"][0]["test_only"])
        self.assertEqual(current["items"][0]["reviewer"], "independent-reviewer")
        (self.root / self.evidence_1[0]).write_bytes(b"changed after apply\n")
        verification = promo.verify_store(promo.project_internal(self.conn), self.root)
        self.assertFalse(verification["ok"])
        self.assertTrue(any(error.startswith("EVIDENCE_SHA256") for error in verification["errors"]))
        (self.root / self.evidence_1[0]).write_bytes(b"synthetic pack one\n")
        self.assertTrue(promo.verify_store(promo.project_internal(self.conn), self.root)["ok"])
        with self.assertRaisesRegex(ValueError, "ALREADY_APPLIED"):
            promo.apply_proposal(self.conn, proposal_id, self.root, policy=self.policy)

        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE events SET event_type = 'TAMPER' WHERE seq = 1")
        self.conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM events WHERE seq = 1")
        self.conn.rollback()
        self.assertEqual(promo.project_internal(self.conn)["events"][0]["event_type"], "PROPOSAL_CREATED")

    def test_conflict_supersede_and_history(self):
        delta_v1 = self.delta(delta_id="KD-SIM-20261224-001")
        self.promote(delta_v1)
        conflict = self.delta(
            items=[self.item(claim="A conflicting claim.", **{"proposed_action": "ADD"})],
            delta_id="KD-SIM-20261224-002",
        )
        blocked = self.propose(conflict)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertTrue(any("CANONICAL_KEY_EXISTS_DIFFERENT_DIGEST" in reason for reason in blocked["blocked_reasons"]))
        with self.assertRaisesRegex(ValueError, "PROPOSAL_NOT_REVIEWABLE"):
            self.approve(blocked["proposal_id"])

        delta_v2 = self.delta(
            items=[self.item(claim="A superseding claim.", **{"proposed_action": "SUPERSEDE"})],
            delta_id="KD-SIM-20261224-003",
        )
        proposed, applied = self.promote(delta_v2)
        self.assertEqual(proposed["items"][0]["computed_action"], "SUPERSEDE")
        self.assertEqual(applied["committed"][0]["version"], 2)
        state = promo.project_internal(self.conn)
        current = promo.current_store(state)
        self.assertEqual(current["items"][0]["version"], 2)
        self.assertEqual(current["items"][0]["claim"], "A superseding claim.")
        versions = state["versions"]["sim.data_foundation.route"]
        self.assertEqual([item["status"] for item in versions], ["SUPERSEDED", "ACTIVE"])
        self.assertEqual(versions[0]["superseded_by"], 2)

        no_change = self.propose(delta_v2, allow_synthetic=True)
        self.assertEqual(no_change["status"], "NO_CHANGE")
        report = promo.build_report(promo.project_internal(self.conn))
        self.assertEqual(report["active_items"], 1)
        self.assertEqual(report["versions_total"], 2)
        self.assertGreaterEqual(report["proposal_statuses"].get("BLOCKED", 0), 1)
        self.assertGreaterEqual(report["proposal_statuses"].get("APPLIED", 0), 2)

        bad_supersede = self.propose(
            self.delta(
                items=[self.item("KN-003", canonical_key="sim.missing.key", proposed_action="SUPERSEDE")],
                delta_id="KD-SIM-20261224-004",
            )
        )
        self.assertEqual(bad_supersede["status"], "BLOCKED")
        self.assertTrue(any("NO_EXISTING_KEY_FOR_SUPERSEDE" in reason for reason in bad_supersede["blocked_reasons"]))

    def test_policy_gates_low_confidence_hold_synthetic_and_human(self):
        low_confidence = self.propose(
            self.delta(items=[self.item(confidence=55)], delta_id="KD-SIM-20261224-101")
        )
        self.assertEqual(low_confidence["status"], "BLOCKED")
        self.assertTrue(any("CONFIDENCE_BELOW_STUDY_60" in reason for reason in low_confidence["blocked_reasons"]))

        hold = self.propose(
            self.delta(items=[self.item(evidence_status="HOLD")], delta_id="KD-SIM-20261224-102")
        )
        self.assertEqual(hold["status"], "BLOCKED")
        self.assertTrue(any("EVIDENCE_STATUS:HOLD" in reason for reason in hold["blocked_reasons"]))

        synthetic = self.delta(delta_id="KD-SIM-20261224-103")
        blocked = self.propose(synthetic, allow_synthetic=False)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertTrue(any("SYNTHETIC_REQUIRES_ALLOW_FLAG" in reason for reason in blocked["blocked_reasons"]))

        synthetic_standard = self.propose(
            self.delta(
                items=[self.item(authority="STANDARD", confidence=95)],
                delta_id="KD-SIM-20261224-104",
            ),
            allow_synthetic=True,
        )
        self.assertEqual(synthetic_standard["status"], "BLOCKED")
        self.assertTrue(any("SYNTHETIC_AUTHORITY_FORBIDDEN" in reason for reason in synthetic_standard["blocked_reasons"]))

        official_item = self.item(
            item_id="KN-010",
            canonical_key="std.example.rule",
            authority="STANDARD",
            confidence=90,
            sources=[self.source(self.evidence_2, source_type="OFFICIAL_TEXT", version="2026")],
        )
        official_delta = self.delta(
            items=[official_item],
            delta_id="KD-SIM-20261224-105", usage="STUDY",
            test_only=False,
        )
        proposed = self.propose(official_delta, allow_synthetic=False)
        self.assertEqual(proposed["status"], "PENDING_REVIEW")
        self.assertEqual(proposed["required_review_role"], "HUMAN_APPROVER")
        with self.assertRaisesRegex(ValueError, "HUMAN_APPROVER_REQUIRED"):
            self.approve(proposed["proposal_id"], role="INDEPENDENT_REVIEWER")
        self.approve(proposed["proposal_id"], reviewer="human-approver", role="HUMAN_APPROVER",
                     review_ref="review")
        with self.assertRaisesRegex(ValueError, "TASK_LEDGER_REQUIRED"):
            promo.apply_proposal(self.conn, proposed["proposal_id"], self.root, policy=self.policy)
        with fixture.ready(self.root, self.conn, proposed["proposal_id"]) as external:
            promo.apply_proposal(self.conn, proposed["proposal_id"], self.root, policy=self.policy)
            self.assertEqual([c.args[1] for c in external["verify_signature"].call_args_list],
                             ["kb-review", "kb-approve"])
        current = promo.current_store(promo.project_internal(self.conn))
        self.assertEqual(current["items"][0]["canonical_key"], "std.example.rule")
        self.assertFalse(current["items"][0]["test_only"])

        mixed = self.propose(
            self.delta(delta_id="KD-SIM-20261224-106"),
            allow_synthetic=True,
        )
        self.assertEqual(mixed["status"], "BLOCKED")
        self.assertTrue(any("SYNTHETIC_MIX_WITH_PRODUCTION_STORE" in reason for reason in mixed["blocked_reasons"]))

    def test_recheck_overdue_and_task_ledger_reference(self):
        overdue = self.propose(
            self.delta(
                items=[self.item(last_checked="2019-12-01", recheck_after="2020-01-01")],
                delta_id="KD-SIM-20261224-201",
            )
        )
        self.assertEqual(overdue["status"], "BLOCKED")
        self.assertTrue(any("RECHECK_OVERDUE:2020-01-01" in reason for reason in overdue["blocked_reasons"]))

        ledger_db = self.root / "tasks.sqlite"
        ledger_conn = tl.connect(ledger_db)
        try:
            tl.create_project(ledger_conn, "SIM", "Synthetic test")
            tl.create_iteration(ledger_conn, "SIM", "IT-SIM-20261224-01", "Iteration 1")
            tl.activate_iteration(ledger_conn, "IT-SIM-20261224-01")
            tl.create_task(
                ledger_conn, "SIM", "IT-SIM-20261224-01", "SIM-E2-REQ-001",
                "Research options", "REQ", initial_state="READY",
            )
            tl.start_run(ledger_conn, "SIM-E2-REQ-001", "PLANNER", "qwen4-35b-a3b")
        finally:
            ledger_conn.close()

        valid = self.propose(
            self.delta(delta_id="KD-SIM-20261224-202"),
            ledger_path=ledger_db,
        )
        self.assertEqual(valid["status"], "PENDING_REVIEW")

        missing_run = self.delta(
            delta_id="KD-SIM-20261224-203",
            source_run="SIM-E2-REQ-001#R9",
        )
        with self.assertRaisesRegex(ValueError, "TASK_LEDGER_RUN_NOT_FOUND"):
            self.propose(missing_run, ledger_path=ledger_db)

    def test_test_store_and_production_store_are_isolated(self):
        self.promote(self.delta(delta_id="KD-SIM-20261224-301"), allow_synthetic=True)
        official_item = self.item(
            item_id="KN-020",
            canonical_key="std.official.rule",
            authority="STANDARD",
            confidence=90,
            sources=[self.source(self.evidence_2, source_type="OFFICIAL_TEXT", version="2026")],
        )
        blocked = self.propose(
            self.delta(items=[official_item], delta_id="KD-SIM-20261224-302", test_only=False),
            allow_synthetic=False,
        )
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertTrue(any("TEST_STORE_REQUIRES_SYNTHETIC" in reason for reason in blocked["blocked_reasons"]))

    def test_policy_cannot_be_weakened_below_baseline(self):
        weak_variants = [
            self.policy_with(require_independent_review=False),
            self.policy_with(human_approver_authorities=[]),
            self.policy_with(human_approver_authorities=["STANDARD"]),
            self.policy_with(min_confidence={"STUDY": 59}),
            self.policy_with(min_search_rounds=1),
            self.policy_with(require_evidence_status="CANDIDATE"),
            self.policy_with(synthetic_requires_flag=False),
        ]
        delta = self.delta()
        for index, weak in enumerate(weak_variants):
            weak_path = self.root / f"weak-policy-{index}.json"
            weak_path.write_text(json.dumps(weak), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "POLICY_BELOW_BASELINE"):
                ks.load_policy(weak_path)
            errors, _ = ks.validate_delta(delta, self.root, policy=weak, allow_synthetic=True)
            self.assertTrue(any("POLICY_BELOW_BASELINE" in error for error in errors))
            with self.assertRaisesRegex(ValueError, "POLICY_BELOW_BASELINE"):
                promo.propose_delta(
                    self.conn, delta, self.root, "worker-agent", policy=weak, allow_synthetic=True
                )
        self.assertEqual(promo.load_events(self.conn), [])

        proposed = self.propose(delta)
        with self.assertRaisesRegex(ValueError, "POLICY_BELOW_BASELINE"):
            self.approve(proposed["proposal_id"], policy=weak_variants[0])
        self.approve(proposed["proposal_id"])
        with self.assertRaisesRegex(ValueError, "POLICY_BELOW_BASELINE"):
            promo.apply_proposal(
                self.conn, proposed["proposal_id"], self.root, policy=weak_variants[0]
            )
        self.assertEqual(promo.project_internal(self.conn)["items"], {})

    def test_policy_tightening_and_drift_are_enforced(self):
        strict_threshold = self.policy_with(min_confidence={"STUDY": 80})
        delta = self.delta(delta_id="KD-SIM-20261224-401")
        proposed = self.propose(delta)
        with self.assertRaisesRegex(ValueError, "POLICY_DRIFT_ELIGIBILITY"):
            self.approve(proposed["proposal_id"], policy=strict_threshold)
        self.approve(proposed["proposal_id"])
        reviewed_record = promo.project_internal(self.conn)["proposals"][proposed["proposal_id"]]
        self.assertEqual(reviewed_record["review"]["policy_sha256"], proposed["policy_sha256"])
        with self.assertRaisesRegex(ValueError, "PROPOSAL_STALE_ELIGIBILITY"):
            promo.apply_proposal(self.conn, proposed["proposal_id"], self.root, policy=strict_threshold)
        applied = promo.apply_proposal(self.conn, proposed["proposal_id"], self.root, policy=self.policy)
        self.assertEqual(applied["status"], "APPLIED")

        human_study = self.policy_with(human_approver_authorities=["STUDY", "STANDARD", "CONTRACT"])
        tight_item = self.item(item_id="KN-030", canonical_key="sim.study.human", confidence=85)
        tight = self.propose(
            self.delta(items=[tight_item], delta_id="KD-SIM-20261224-402"),
            policy=human_study,
        )
        self.assertEqual(tight["required_review_role"], "HUMAN_APPROVER")
        self.assertEqual(tight["policy_sha256"], ks.sha256_text(ks.canonical_json(human_study)))
        record = promo.project_internal(self.conn)["proposals"][tight["proposal_id"]]
        self.assertEqual(
            record["policy_sha256"], ks.sha256_text(ks.canonical_json(record["policy"]))
        )
        with self.assertRaisesRegex(ValueError, "HUMAN_APPROVER_REQUIRED"):
            self.approve(tight["proposal_id"], policy=self.policy)
        self.approve(tight["proposal_id"], reviewer="human-approver", role="HUMAN_APPROVER", policy=self.policy)
        applied_tight = promo.apply_proposal(
            self.conn, tight["proposal_id"], self.root, policy=self.policy
        )
        self.assertEqual(applied_tight["status"], "APPLIED")
        self.assertEqual(applied_tight["committed"][0]["canonical_key"], "sim.study.human")

        role_item = self.item(item_id="KN-031", canonical_key="sim.study.role", confidence=85)
        by_independent = self.propose(
            self.delta(items=[role_item], delta_id="KD-SIM-20261224-403")
        )
        self.assertEqual(by_independent["required_review_role"], "INDEPENDENT_REVIEWER")
        self.approve(by_independent["proposal_id"])
        with self.assertRaisesRegex(ValueError, "HUMAN_APPROVER_REQUIRED"):
            promo.apply_proposal(
                self.conn, by_independent["proposal_id"], self.root, policy=human_study
            )
        self.assertEqual(len(promo.current_store(promo.project_internal(self.conn))["items"]), 2)

        review_drift_item = self.item(item_id="KN-032", canonical_key="sim.study.role2", confidence=85)
        review_drift = self.propose(
            self.delta(items=[review_drift_item], delta_id="KD-SIM-20261224-404")
        )
        with self.assertRaisesRegex(ValueError, "HUMAN_APPROVER_REQUIRED"):
            self.approve(review_drift["proposal_id"], policy=human_study)

    def test_raising_repository_baseline_keeps_history_readable_and_drifts_forward(self):
        low_review = self.propose(
            self.delta(
                items=[self.item(item_id="KN-060", canonical_key="sim.baseline.review", confidence=72)],
                delta_id="KD-SIM-20261224-801",
            )
        )
        low_apply = self.propose(
            self.delta(
                items=[self.item(item_id="KN-061", canonical_key="sim.baseline.apply", confidence=72)],
                delta_id="KD-SIM-20261224-802",
            )
        )
        high = self.propose(
            self.delta(
                items=[self.item(item_id="KN-062", canonical_key="sim.baseline.high", confidence=85)],
                delta_id="KD-SIM-20261224-803",
            )
        )
        for proposal in (low_review, low_apply, high):
            self.assertEqual(proposal["status"], "PENDING_REVIEW")
        self.approve(low_apply["proposal_id"])

        new_baseline = self.policy_with(min_confidence={"STUDY": 80})
        new_baseline_path = self.root / "promotion_policy_study80.json"
        new_baseline_path.write_text(json.dumps(new_baseline), encoding="utf-8")

        with mock.patch.object(ks, "POLICY_PATH", new_baseline_path):
            self.assertEqual(ks.load_policy()["min_confidence_by_authority"]["STUDY"], 80)
            state = promo.project_internal(self.conn)
            self.assertEqual(
                set(state["proposals"]),
                {low_review["proposal_id"], low_apply["proposal_id"], high["proposal_id"]},
            )
            self.assertEqual(
                state["proposals"][low_review["proposal_id"]]["policy_sha256"],
                low_review["policy_sha256"],
            )
            self.assertEqual(promo.build_report(state)["proposal_count"], 3)
            self.assertEqual(promo.current_store(state)["items"], [])
            self.assertTrue(promo.verify_store(state, self.root)["ok"])
            status_output = io.StringIO()
            with contextlib.redirect_stdout(status_output):
                status_code = promo.main(
                    ["--db", str(self.db), "status", "--proposal", low_review["proposal_id"]]
                )
            self.assertEqual(status_code, 0)
            self.assertEqual(
                json.loads(status_output.getvalue())["proposal_id"], low_review["proposal_id"]
            )

            effective = ks.combine_strictest_policy(self.policy, ks.load_policy())
            self.assertEqual(
                effective["min_confidence_by_authority"],
                {"STUDY": 80, "INTERNAL": 75, "STANDARD": 90, "CONTRACT": 90},
            )

            with self.assertRaisesRegex(ValueError, "POLICY_DRIFT_ELIGIBILITY"):
                promo.review_proposal(
                    self.conn, low_review["proposal_id"], "independent-reviewer", "APPROVE",
                    "Reviewed synthetic evidence and scope.",
                )
            with self.assertRaisesRegex(ValueError, "PROPOSAL_STALE_ELIGIBILITY"):
                promo.apply_proposal(self.conn, low_apply["proposal_id"], self.root)

            reviewed = promo.review_proposal(
                self.conn, high["proposal_id"], "independent-reviewer", "APPROVE",
                "Reviewed synthetic evidence and scope.",
            )
            self.assertEqual(reviewed["status"], "APPROVED")
            applied = promo.apply_proposal(self.conn, high["proposal_id"], self.root)
            self.assertEqual(applied["status"], "APPLIED")
            state = promo.project_internal(self.conn)
            self.assertEqual(list(state["items"]), ["sim.baseline.high"])
            self.assertEqual(
                state["proposals"][high["proposal_id"]]["apply"]["policy_sha256"],
                ks.sha256_text(ks.canonical_json(ks.load_policy())),
            )

            blocked_new = promo.propose_delta(
                self.conn,
                self.delta(
                    items=[self.item(item_id="KN-063", canonical_key="sim.baseline.new", confidence=72)],
                    delta_id="KD-SIM-20261224-804",
                ),
                self.root, "worker-agent", policy=None, allow_synthetic=True,
            )
            self.assertEqual(blocked_new["status"], "BLOCKED")
            self.assertTrue(
                any("CONFIDENCE_BELOW_STUDY_80" in reason for reason in blocked_new["blocked_reasons"])
            )

    def test_ledger_policy_sha_mismatch_is_rejected(self):
        conn = promo.connect(self.root / "policy-tamper.sqlite")
        self.addCleanup(conn.close)
        delta = self.delta(delta_id="KD-SIM-20261224-405")
        payload = {
            "proposed_by": "worker-agent",
            "delta_sha256": ks.delta_sha256(delta),
            "policy": self.policy_with(min_confidence={"STUDY": 80}),
            "policy_sha256": ks.sha256_text(ks.canonical_json(self.policy)),
            "delta": delta,
            "items": [],
            "status": "PENDING_REVIEW",
            "test_only": True,
            "allowed_synthetic": True,
            "required_review_role": "INDEPENDENT_REVIEWER",
        }
        body = ks.canonical_json(payload)
        conn.execute(
            """INSERT INTO events
            (occurred_at, event_type, proposal_id, review_id, canonical_key, actor, payload_json, receipt_sha)
            VALUES (?, 'PROPOSAL_CREATED', ?, NULL, NULL, 'worker-agent', ?, ?)""",
            ("2026-12-25T00:00:00+00:00", "PR-KD-SIM-20261224-405-R1", body, ks.sha256_text(body)),
        )
        with self.assertRaisesRegex(ValueError, "LEDGER_POLICY_SHA_MISMATCH"):
            promo.project_internal(conn)

    def test_mixed_synthetic_and_nonsynthetic_delta_is_rejected(self):
        mixed = self.delta(
            items=[self.item(item_id="KN-001"), self.official_item(item_id="KN-002")],
            delta_id="KD-SIM-20261224-501",
            test_only=False,
        )
        errors, _ = ks.validate_delta(mixed, self.root, policy=self.policy, allow_synthetic=True)
        self.assertIn("MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS", errors)
        with self.assertRaisesRegex(ValueError, "MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS"):
            self.propose(mixed, allow_synthetic=True)
        self.assertEqual(promo.load_events(self.conn), [])

        mixed_without_flag = copy.deepcopy(mixed)
        mixed_without_flag.pop("test_only")
        errors, _ = ks.validate_delta(mixed_without_flag, self.root, policy=self.policy, allow_synthetic=True)
        self.assertIn("MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS", errors)
        with self.assertRaisesRegex(ValueError, "MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS"):
            self.propose(mixed_without_flag, allow_synthetic=True)
        self.assertEqual(promo.load_events(self.conn), [])

    def test_interleaved_apply_enforces_bidirectional_isolation(self):
        synthetic_delta = self.delta(
            items=[self.item(item_id="KN-050", canonical_key="sim.iso.synthetic")],
            delta_id="KD-SIM-20261224-510",
        )
        official_delta = self.delta(
            items=[self.official_item(item_id="KN-051", canonical_key="std.iso.official")],
            delta_id="KD-SIM-20261224-511", usage="STUDY",
            test_only=False,
        )

        test_first_syn = self.propose(synthetic_delta, allow_synthetic=True)
        test_first_off = self.propose(official_delta, allow_synthetic=False)
        self.assertEqual(test_first_syn["status"], "PENDING_REVIEW")
        self.assertEqual(test_first_off["status"], "PENDING_REVIEW")
        self.approve(test_first_syn["proposal_id"])
        self.approve(test_first_off["proposal_id"])
        promo.apply_proposal(self.conn, test_first_syn["proposal_id"], self.root, policy=self.policy)
        with self.assertRaisesRegex(ValueError, "TEST_STORE_REQUIRES_SYNTHETIC"):
            promo.apply_proposal(self.conn, test_first_off["proposal_id"], self.root, policy=self.policy)
        state = promo.project_internal(self.conn)
        self.assertEqual(state["revision"], 1)
        self.assertEqual(list(state["items"]), ["sim.iso.synthetic"])
        self.assertTrue(state["items"]["sim.iso.synthetic"]["test_only"])

        conn2 = promo.connect(self.root / "reverse-isolation.sqlite")
        self.addCleanup(conn2.close)
        prod_first_syn = promo.propose_delta(
            conn2, synthetic_delta, self.root, "worker-agent",
            policy=self.policy, allow_synthetic=True,
        )
        prod_first_off = promo.propose_delta(
            conn2, official_delta, self.root, "worker-agent",
            policy=self.policy, allow_synthetic=False,
        )
        self.assertEqual(prod_first_syn["status"], "PENDING_REVIEW")
        self.assertEqual(prod_first_off["status"], "PENDING_REVIEW")
        for result in (prod_first_syn, prod_first_off):
            promo.review_proposal(
                conn2, result["proposal_id"], "independent-reviewer", "APPROVE",
                "Reviewed synthetic evidence and scope.", policy=self.policy, review_ref="review",
            )
        with fixture.ready(self.root, conn2, prod_first_off["proposal_id"]):
            promo.apply_proposal(conn2, prod_first_off["proposal_id"], self.root, policy=self.policy)
        with self.assertRaisesRegex(ValueError, "SYNTHETIC_MIX_WITH_PRODUCTION_STORE"):
            promo.apply_proposal(conn2, prod_first_syn["proposal_id"], self.root, policy=self.policy)
        state2 = promo.project_internal(conn2)
        self.assertEqual(state2["revision"], 1)
        self.assertEqual(list(state2["items"]), ["std.iso.official"])
        self.assertFalse(state2["items"]["std.iso.official"]["test_only"])

    def test_concurrent_apply_same_proposal_applies_once(self):
        proposed = self.propose(self.delta(delta_id="KD-SIM-20261224-601"))
        self.approve(proposed["proposal_id"])
        barrier = threading.Barrier(2)
        outcomes, errors, unexpected = [], [], []
        lock = threading.Lock()

        def worker():
            conn = None
            try:
                conn = promo.connect(self.db)
                barrier.wait(timeout=10)
                result = promo.apply_proposal(
                    conn, proposed["proposal_id"], self.root, policy=self.policy
                )
                with lock:
                    outcomes.append(result)
            except ValueError as exc:
                with lock:
                    errors.append(str(exc))
            except Exception as exc:
                with lock:
                    unexpected.append(repr(exc))
            finally:
                if conn is not None:
                    conn.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(unexpected, [])
        self.assertEqual(len(outcomes), 1, (outcomes, errors))
        self.assertEqual(len(errors), 1, (outcomes, errors))
        self.assertRegex(errors[0], r"ALREADY_APPLIED|PROMOTION_DB_BUSY")
        self.assertEqual(outcomes[0]["status"], "APPLIED")
        state = promo.project_internal(self.conn)
        self.assertEqual(state["revision"], 1)
        self.assertEqual(len(state["items"]), 1)
        self.assertEqual(
            [event["event_type"] for event in state["events"]],
            ["PROPOSAL_CREATED", "PROPOSAL_REVIEWED", "PROMOTION_APPLIED"],
        )

    def test_concurrent_propose_creates_distinct_proposal_ids(self):
        delta = self.delta(delta_id="KD-SIM-20261224-602")
        barrier = threading.Barrier(2)
        results, unexpected = [], []
        lock = threading.Lock()

        def worker():
            conn = None
            try:
                conn = promo.connect(self.db)
                barrier.wait(timeout=10)
                result = promo.propose_delta(
                    conn, delta, self.root, "worker-agent",
                    policy=self.policy, allow_synthetic=True,
                )
                with lock:
                    results.append(result)
            except Exception as exc:
                with lock:
                    unexpected.append(repr(exc))
            finally:
                if conn is not None:
                    conn.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(unexpected, [])
        self.assertEqual(
            sorted(result["proposal_id"] for result in results),
            ["PR-KD-SIM-20261224-602-R1", "PR-KD-SIM-20261224-602-R2"],
        )
        self.assertTrue(all(result["status"] == "PENDING_REVIEW" for result in results))
        self.assertEqual(len(promo.load_events(self.conn)), 2)

    def test_event_ledger_enforces_uniqueness_constraints(self):
        proposed = self.propose(self.delta(delta_id="KD-SIM-20261224-603"))
        self.approve(proposed["proposal_id"])
        promo.apply_proposal(self.conn, proposed["proposal_id"], self.root, policy=self.policy)
        events = promo.load_events(self.conn)
        created, reviewed = events[0], events[1]
        body = ks.canonical_json({"duplicate": True})
        receipt = ks.sha256_text(body)
        insert_sql = """INSERT INTO events
            (occurred_at, event_type, proposal_id, review_id, canonical_key, actor, payload_json, receipt_sha)
            VALUES (?, ?, ?, ?, NULL, 'attacker', ?, ?)"""
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                insert_sql,
                ("2026-12-25T00:00:00+00:00", "PROPOSAL_CREATED", created["proposal_id"], None, body, receipt),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                insert_sql,
                ("2026-12-25T00:00:00+00:00", "PROMOTION_APPLIED", created["proposal_id"], None, body, receipt),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                insert_sql,
                ("2026-12-25T00:00:00+00:00", "PROPOSAL_REVIEWED", created["proposal_id"], reviewed["review_id"], body, receipt),
            )
        self.assertEqual(len(promo.load_events(self.conn)), 3)

    def test_bad_input_structures_return_structured_errors(self):
        baseline = self.delta()
        cases = []
        sources_null = copy.deepcopy(baseline)
        sources_null["items"][0]["sources"] = None
        cases.append((sources_null, "SOURCES_MUST_BE_NONEMPTY_LIST"))
        items_null = copy.deepcopy(baseline)
        items_null["items"] = None
        cases.append((items_null, "ITEMS_MUST_BE_NONEMPTY_LIST"))
        items_string = copy.deepcopy(baseline)
        items_string["items"] = "not-a-list"
        cases.append((items_string, "ITEMS_MUST_BE_NONEMPTY_LIST"))
        bad_items = copy.deepcopy(baseline)
        bad_items["items"] = [None, 7]
        cases.append((bad_items, "NOT_OBJECT"))
        bad_sources = copy.deepcopy(baseline)
        bad_sources["items"][0]["sources"] = [None, "x"]
        cases.append((bad_sources, "NOT_OBJECT"))
        bad_layer = copy.deepcopy(baseline)
        bad_layer["items"][0]["layer"] = ["METHOD"]
        cases.append((bad_layer, "BAD_LAYER"))
        for bad, expected in cases:
            errors, _ = ks.validate_delta(bad, self.root, policy=self.policy, allow_synthetic=True)
            self.assertTrue(any(expected in error for error in errors), (expected, errors))
            info = ks.summary(bad)
            self.assertIn("items", info)
            self.assertIn("synthetic_items", info)
        errors, _ = ks.validate_delta(["not-an-object"], self.root, policy=self.policy)
        self.assertIn("TOP_NOT_OBJECT", errors)
        self.assertEqual(ks.summary(["not-an-object"])["items"], 0)

    def test_unreadable_evidence_nul_path_and_output_errors(self):
        validate_script = ROOT / "knowledge" / "validate_delta.py"
        nul_delta = self.delta(delta_id="KD-SIM-20261224-901")
        nul_delta["items"][0]["sources"][0]["evidence_path"] = "evidence/\x00pack.md"
        errors, _ = ks.validate_delta(nul_delta, self.root, policy=self.policy, allow_synthetic=True)
        self.assertTrue(any("BAD_EVIDENCE_PATH" in error for error in errors))
        nul_path = self.root / "nul-delta.json"
        nul_path.write_text(json.dumps(nul_delta), encoding="utf-8")
        nul_cli = subprocess.run(
            [sys.executable, "-IB", str(validate_script), str(nul_path),
             "--root", str(self.root), "--allow-synthetic"],
            text=True, capture_output=True,
        )
        self.assertEqual(nul_cli.returncode, 1, nul_cli.stderr)
        self.assertIn("BAD_EVIDENCE_PATH", nul_cli.stdout)
        self.assertNotIn("Traceback", nul_cli.stderr)

        with mock.patch.object(ks, "sha256_file", side_effect=PermissionError("denied")):
            errors, _ = ks.validate_delta(
                self.delta(delta_id="KD-SIM-20261224-902"), self.root,
                policy=self.policy, allow_synthetic=True,
            )
        self.assertTrue(any(error.startswith("EVIDENCE_UNREADABLE") for error in errors))

        valid_path = self.root / "valid-delta.json"
        valid_path.write_text(json.dumps(self.delta(delta_id="KD-SIM-20261224-903")), encoding="utf-8")
        out_dir = self.root / "out-is-a-dir"
        out_dir.mkdir()
        out_failure = subprocess.run(
            [sys.executable, "-IB", str(validate_script), str(valid_path),
             "--root", str(self.root), "--allow-synthetic", "--out", str(out_dir)],
            text=True, capture_output=True,
        )
        self.assertEqual(out_failure.returncode, 2, out_failure.stderr)
        self.assertIn("OUTPUT_ERROR", out_failure.stderr)
        self.assertNotIn("Traceback", out_failure.stderr)

        if hasattr(os, "geteuid") and os.geteuid() != 0:
            locked = self.root / "evidence" / "locked.md"
            locked.write_bytes(b"locked evidence\n")
            locked.chmod(0)
            self.addCleanup(locked.chmod, 0o600)
            locked_delta = self.delta(delta_id="KD-SIM-20261224-904")
            locked_delta["items"][0]["sources"][0]["evidence_path"] = "evidence/locked.md"
            locked_path = self.root / "locked-delta.json"
            locked_path.write_text(json.dumps(locked_delta), encoding="utf-8")
            locked_cli = subprocess.run(
                [sys.executable, "-IB", str(validate_script), str(locked_path),
                 "--root", str(self.root), "--allow-synthetic"],
                text=True, capture_output=True,
            )
            self.assertEqual(locked_cli.returncode, 1, locked_cli.stderr)
            self.assertIn("EVIDENCE_UNREADABLE", locked_cli.stdout)
            self.assertNotIn("Traceback", locked_cli.stderr)

    def test_cli_bad_inputs_and_weakened_policy_exit_cleanly(self):
        validate_script = ROOT / "knowledge" / "validate_delta.py"
        promotion_script = ROOT / "knowledge" / "promotion.py"
        bad = self.delta()
        bad["items"][0]["sources"] = None
        bad_path = self.root / "bad-delta.json"
        bad_path.write_text(json.dumps(bad), encoding="utf-8")

        validation = subprocess.run(
            [sys.executable, "-IB", str(validate_script), str(bad_path), "--root", str(self.root), "--allow-synthetic"],
            text=True, capture_output=True,
        )
        self.assertEqual(validation.returncode, 1, validation.stderr)
        self.assertIn("RESULT FAIL", validation.stdout)
        self.assertIn("SOURCES_MUST_BE_NONEMPTY_LIST", validation.stdout)
        self.assertNotIn("Traceback", validation.stderr)

        missing = subprocess.run(
            [sys.executable, "-IB", str(validate_script), str(self.root / "missing.json"), "--root", str(self.root)],
            text=True, capture_output=True,
        )
        self.assertEqual(missing.returncode, 2)
        self.assertIn("INPUT_ERROR", missing.stderr)
        self.assertNotIn("Traceback", missing.stderr)

        cli_db = self.root / "bad-input.sqlite"
        init = subprocess.run(
            [sys.executable, "-IB", str(promotion_script), "--db", str(cli_db), "init"],
            text=True, capture_output=True,
        )
        self.assertEqual(init.returncode, 0, init.stderr)
        proposed = subprocess.run(
            [sys.executable, "-IB", str(promotion_script), "--db", str(cli_db), "propose",
             "--delta", str(bad_path), "--root", str(self.root),
             "--proposed-by", "cli-worker", "--allow-synthetic"],
            text=True, capture_output=True,
        )
        self.assertEqual(proposed.returncode, 1, proposed.stderr)
        self.assertIn("PROMOTION_ERROR DELTA_INVALID", proposed.stderr)
        self.assertIn("SOURCES_MUST_BE_NONEMPTY_LIST", proposed.stderr)
        self.assertNotIn("Traceback", proposed.stderr)

        weak_policy = self.policy_with(require_independent_review=False, human_approver_authorities=[])
        weak_path = self.root / "weak-policy.json"
        weak_path.write_text(json.dumps(weak_policy), encoding="utf-8")
        valid_delta_path = self.root / "valid-delta.json"
        valid_delta_path.write_text(json.dumps(self.delta(delta_id="KD-SIM-20261224-701")), encoding="utf-8")
        weak_proposal = subprocess.run(
            [sys.executable, "-IB", str(promotion_script), "--db", str(cli_db), "propose",
             "--delta", str(valid_delta_path), "--root", str(self.root),
             "--proposed-by", "cli-worker", "--policy", str(weak_path), "--allow-synthetic"],
            text=True, capture_output=True,
        )
        self.assertEqual(weak_proposal.returncode, 1, weak_proposal.stderr)
        self.assertIn("POLICY_BELOW_BASELINE", weak_proposal.stderr)
        self.assertNotIn("Traceback", weak_proposal.stderr)
        conn = promo.connect(cli_db)
        self.addCleanup(conn.close)
        self.assertEqual(promo.load_events(conn), [])

    def test_cli_validate_and_promotion_end_to_end(self):
        delta_path = self.root / "knowledge-delta.json"
        delta_path.write_text(
            json.dumps(self.delta(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        validate_script = ROOT / "knowledge" / "validate_delta.py"
        validation = subprocess.run(
            [sys.executable, "-IB", str(validate_script), str(delta_path), "--root", str(self.root), "--allow-synthetic"],
            text=True, capture_output=True,
        )
        self.assertEqual(validation.returncode, 0, validation.stderr)
        self.assertIn("RESULT OK", validation.stdout)

        cli_db = self.root / "cli-promotion.sqlite"
        promotion_script = ROOT / "knowledge" / "promotion.py"

        def run_cli(*args):
            return subprocess.run(
                [sys.executable, "-IB", str(promotion_script), "--db", str(cli_db), *args],
                text=True, capture_output=True,
            )

        init = run_cli("init")
        self.assertEqual(init.returncode, 0, init.stderr)
        proposed = run_cli(
            "propose", "--delta", str(delta_path), "--root", str(self.root),
            "--proposed-by", "cli-worker", "--allow-synthetic",
        )
        self.assertEqual(proposed.returncode, 0, proposed.stderr)
        proposal_id = json.loads(proposed.stdout)["proposal_id"]
        reviewed = run_cli(
            "review", "--proposal", proposal_id, "--reviewer", "independent-reviewer",
            "--decision", "APPROVE", "--basis", "Reviewed synthetic evidence.",
        )
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        applied = run_cli("apply", "--proposal", proposal_id, "--root", str(self.root))
        self.assertEqual(applied.returncode, 0, applied.stderr)
        store_path = self.root / "knowledge-store.json"
        exported = run_cli("export", "--out", str(store_path))
        self.assertEqual(exported.returncode, 0, exported.stderr)
        exported_store = json.loads(store_path.read_text(encoding="utf-8"))
        self.assertEqual(exported_store["schema"], ks.STORE_SCHEMA_ID)
        self.assertEqual(len(exported_store["items"]), 1)
        verified = run_cli("verify", "--root", str(self.root))
        self.assertEqual(verified.returncode, 0, verified.stderr)
        report = run_cli("report")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(json.loads(report.stdout)["active_items"], 1)


if __name__ == "__main__":
    unittest.main()
