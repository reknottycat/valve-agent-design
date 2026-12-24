"""Tests for knowledge deltas, append-only promotion and review gates."""
import contextlib
import copy
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "knowledge"))
sys.path.insert(0, str(ROOT / "workflow"))

import knowledge_schema as ks
import promotion as promo
import task_ledger as tl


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
            "locator": "full",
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

    def propose(self, delta, *, allow_synthetic=True, proposed_by="worker-agent", ledger_path=None):
        return promo.propose_delta(
            self.conn, delta, self.root, proposed_by,
            policy=self.policy, allow_synthetic=allow_synthetic, ledger_path=ledger_path,
        )

    def approve(self, proposal_id, *, reviewer="independent-reviewer", role="INDEPENDENT_REVIEWER", decision="APPROVE"):
        return promo.review_proposal(
            self.conn, proposal_id, reviewer, decision, "Reviewed synthetic evidence and scope.",
            role=role, policy=self.policy,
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
            delta_id="KD-SIM-20261224-105",
            test_only=False,
        )
        proposed = self.propose(official_delta, allow_synthetic=False)
        self.assertEqual(proposed["status"], "PENDING_REVIEW")
        self.assertEqual(proposed["required_review_role"], "HUMAN_APPROVER")
        with self.assertRaisesRegex(ValueError, "HUMAN_APPROVER_REQUIRED"):
            self.approve(proposed["proposal_id"], role="INDEPENDENT_REVIEWER")
        self.approve(proposed["proposal_id"], reviewer="human-approver", role="HUMAN_APPROVER")
        promo.apply_proposal(self.conn, proposed["proposal_id"], self.root, policy=self.policy)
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
