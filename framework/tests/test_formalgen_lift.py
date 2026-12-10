"""Identity, physical-role separation, and negative feedback integration checks."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework/tools"))
import formalgen_lift as runner
from lift_research_core import evaluate_lift_study


class FormalgenLiftIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        lock = runner.read_json(ROOT / runner.PACKET / "inputs.lock.json")
        source = runner.read_json(ROOT / runner.PACKET / "source_card.json")
        names = set(lock["files"]) | {r["path"] for r in source["sources"]}
        names |= {str(runner.PACKET / "inputs.lock.json")}
        names |= {"framework/tools/" + p for p in
                  ("formalgen_lift.py", "lift_research_core.py", "research_formula_contract.py")}
        for path in (ROOT / runner.FORMAL).iterdir():
            if path.is_file():
                names.add(str(path.relative_to(ROOT)))
        for name in names:
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        self.out = Path(self.tmp.name) / "result"

    def test_mathematical_task_has_its_own_dependencies_and_does_not_run_tools(self):
        # No private standards or geometry archive was copied to the fixture.
        with patch.object(runner.subprocess, "run", side_effect=AssertionError("Unexpected subprocess")):
            result = runner.run_study(self.out, root=self.root)
        self.assertEqual(result["status"], "CONDITIONAL_ARITHMETIC_READY", result["errors"])
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN")
        self.assertFalse(result["solver_started"])
        self.assertFalse(result["physical_validated"])
        self.assertEqual(result["reference_review"]["sample_count"], 5)
        self.assertEqual(result["study"]["T36"]["product_decision"], "HOLD")

    def test_mutated_source_is_blocked_before_arithmetic(self):
        p = self.root / "framework/evidence/physical-input-recovery/flow_study_plan_R1_original.json"
        p.write_text(p.read_text().replace('"nominal_diameter_m": 0.2', '"nominal_diameter_m": 0.4'))
        result = runner.run_study(self.out, root=self.root)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertNotIn("study", result)
        self.assertIn("SOURCE_BYTES_CHANGED:r1_flow_plan", result["errors"][0])

    def test_rehashing_a_changed_theory_and_lock_cannot_self_approve(self):
        p = self.root / runner.PACKET / "theory_card.json"
        d = runner.read_json(p)
        d["proxy"]["measured"] = True
        p.write_text(json.dumps(d))
        lock_path = self.root / runner.PACKET / "inputs.lock.json"
        lock = runner.read_json(lock_path)
        lock["files"][str(runner.PACKET / "theory_card.json")] = runner.sha256(p)
        lock_path.write_text(json.dumps(lock))
        with self.assertRaisesRegex(ValueError, "REVIEWED_INPUT_LOCK_CHANGED"):
            runner.check_inputs(self.root)

    def test_changed_frozen_statement_rejected_before_compilation(self):
        p = self.root / runner.FORMAL / "Specification.lean"
        p.write_text(p.read_text().replace("diameter / 4 ≤ lift", "diameter / 3 ≤ lift"))
        with patch.object(runner.subprocess, "run", side_effect=AssertionError("Unexpected subprocess")):
            result = runner.run_study(self.out, verify_proof=True, root=self.root)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("INPUT_HASH_MISMATCH", result["errors"][0])

    def test_dimension_check_is_executable_and_separate_from_lean(self):
        card = runner.read_json(self.root / runner.PACKET / "theory_card.json")
        report = runner.check_dimensions(card)
        self.assertFalse(report["lean_proved"])
        self.assertEqual(len(report["relations"]), 7)
        card["relations"][1]["expression"] = "pi * D_curtain + h"
        with self.assertRaisesRegex(ValueError, "DIMENSION_MISMATCH:Ac"):
            runner.check_dimensions(card)

    def test_dimension_checker_cannot_execute_input_expressions(self):
        with self.assertRaisesRegex(ValueError, "INVALID_DIMENSION_EXPRESSION"):
            runner.expression_dimension("__import__('os').system('false')", {})

    def test_reference_feedback_rejects_wrong_area_and_wrong_flow_response(self):
        base, cards, _ = runner.check_inputs(self.root)
        original = evaluate_lift_study(base, cards["theory_card"])
        wrong = deepcopy(original)
        wrong["candidates"][0]["geometric_reference"]["ideal_area_ratio"] = 1.2
        with self.assertRaisesRegex(ValueError, "INDEPENDENT_REFERENCE_MISMATCH"):
            runner.compare_reference(wrong, cards["frozen_reference"])
        wrong = deepcopy(original)
        wrong["controls"][0]["flow_reference"]["reference_velocity_m_s"] *= 2
        with self.assertRaisesRegex(ValueError, "FLOW_CONTROL_REFERENCE_MISMATCH"):
            runner.compare_reference(wrong, cards["frozen_reference"])

    def test_old_proof_receipt_rejects_changed_proof_bytes(self):
        receipt = runner.read_json(self.root / runner.FORMAL / "verification.receipt.json")
        log = self.root / runner.FORMAL / "verification.receipt.log"
        self.assertTrue(runner.check_receipt(self.root, receipt, log))
        p = self.root / runner.FORMAL / "Proofs.lean"
        p.write_text(p.read_text() + "\n-- changed proof source\n")
        with self.assertRaisesRegex(ValueError, "STALE_PROOF_SOURCE:Proofs.lean"):
            runner.check_receipt(self.root, receipt, log)

    def test_claimed_pass_with_unapproved_axiom_or_missing_kernel_run_is_rejected(self):
        receipt = runner.read_json(self.root / runner.FORMAL / "verification.receipt.json")
        log = self.root / runner.FORMAL / "verification.receipt.log"
        bad = deepcopy(receipt)
        bad["theorems"][0]["axioms"].append("sorryAx")
        with self.assertRaisesRegex(ValueError, "LEAN_AXIOM_AUDIT_FAILED"):
            runner.check_receipt(self.root, bad, log)
        bad = deepcopy(receipt)
        bad["commands"] = []
        with self.assertRaisesRegex(ValueError, "LEAN_COMMAND_NOT_SUCCESSFUL"):
            runner.check_receipt(self.root, bad, log)

    def test_incomplete_or_relabelled_proof_receipt_is_not_accepted(self):
        receipt = runner.read_json(self.root / runner.FORMAL / "verification.receipt.json")
        log = self.root / runner.FORMAL / "verification.receipt.log"
        mutations = [
            lambda r: r["theorems"][0].pop("axioms"),
            lambda r: r["theorems"][0].update(obligation="Unrelated.Prop"),
            lambda r: r.update(dependencies=[]),
            lambda r: r.update(frozen_specification_sha256="0" * 64),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                bad = deepcopy(receipt)
                mutate(bad)
                with self.assertRaises(ValueError):
                    runner.check_receipt(self.root, bad, log)

    def test_failed_rerun_invalidates_prior_decision_artifacts(self):
        first = runner.run_study(self.out, root=self.root)
        self.assertEqual(first["status"], "CONDITIONAL_ARITHMETIC_READY")
        source = self.root / runner.PACKET / "theory_card.json"
        source.write_text(source.read_text() + " ")
        failed = runner.run_study(self.out, root=self.root)
        self.assertEqual(failed["status"], "BLOCKED")
        decision = runner.read_json(self.out / "decision.json")
        self.assertEqual(decision["status"], "BLOCKED")
        self.assertNotIn("result", decision)
        self.assertEqual(runner.read_json(self.out / "lean.receipt.json")["status"], "NOT_RUN_THIS_INVOCATION")

    def test_lean_unavailable_cannot_be_promoted_by_archived_success(self):
        with patch.object(runner.subprocess, "run", side_effect=OSError("No toolchain")):
            result = runner.run_study(self.out, verify_proof=True, root=self.root)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN")
        self.assertFalse(result["physical_validated"])


if __name__ == "__main__":
    unittest.main()
