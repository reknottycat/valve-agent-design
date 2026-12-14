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

    def test_generator_cannot_replace_the_reviewers_parent_in_place(self):
        def changed_parent(base, theory):
            base["geometry_revision"] = "0" * 64
            return evaluate_lift_study(base, theory)

        with patch.object(runner, "evaluate_lift_study", side_effect=changed_parent):
            result = runner.run_study(self.out, review_pose=True)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("LIFT_REVIEW_MISMATCH:candidate_id", result["errors"][0])
        self.assertNotIn("study", result)

    def test_wrong_lineage_or_release_cannot_reach_a_decision(self):
        base, cards, _ = runner.check_inputs(self.root)
        original = evaluate_lift_study(base, cards["theory_card"])
        self.assertEqual(original["candidates"][2]["lift_mm"], 50)
        def stale_reuse(s, c):
            impact = c["change_impact"]
            impact.update(reusable_under_unchanged_inputs=["parent_CAD_geometry"], recompute_reference=[])
            s["T37"]["change_request"]["change_impact"] = deepcopy(impact)

        changes = {
            "inherited_geometry": lambda s, c: c.update(geometry_revision=base["geometry_revision"]),
            "wrong_parent": lambda s, c: c.update(parent_candidate_id=c["candidate_id"]),
            "stale_digest": lambda s, c: c.update(parameter_sha256="0" * 64),
            "wrong_unit": lambda s, c: c["normalized_parameters"]["lift"].update(unit="mm"),
            "wrong_role": lambda s, c: c["normalized_parameters"]["Q_target"].update(role="measured_flow"),
            "wrong_flow": lambda s, c: c.update(flow_m3_h=80),
            "missing_invalidation": lambda s, c: c["change_impact"]["invalidate"].remove("mesh"),
            "control_wrong_reuse": lambda s, c: s["controls"][0]["change_impact"].update(geometry_reuse=False),
            "fake_observation": lambda s, c: c.update(actual_dp_Pa=1000),
            "wrong_screen": lambda s, c: c["geometric_reference"].update(meets_ideal_area_screen=False),
            "duplicate": lambda s, c: s["candidates"].append(c),
            "selection": lambda s, c: s["T36"].update(selected_candidate_id=s["parent"]["candidate_id"]),
            "false_pass": lambda s, c: s["T36"].update(product_decision="PASS"),
            "wrong_patch": lambda s, c: s["T37"]["change_request"]["parameter_patch"][0].update(to=55),
            "unpaused": lambda s, c: s["T37"].update(operator_paused=False),
            "feedback": lambda s, c: s["feedback"][2].update(actual_pressure_loss_inferred=True),
            "stale_reuse": stale_reuse,
            "false_proof": lambda s, c: s["formal_proof"].update(status="FRESH_KERNEL_VERIFIED"),
            "unknown_theorem": lambda s, c: c.update(theorem_ids_required=["ValveLift.noSuchProof"]),
            "stale_binding": lambda s, c: c.update(formal_model_binding={"model_sha256": "0" * 64}),
            "false_physics": lambda s, c: s["T35"]["evidence"][-1].update(status="VALIDATED"),
            "empty_evidence": lambda s, c: s["T35"].update(evidence=[]),
            "failed_domain": lambda s, c: c["admissibility"]["checks"].update(within_research_envelope=False),
            "false_area": lambda s, c: c["geometric_reference"].update(ideal_curtain_area_m2=0),
            "no_prerequisite": lambda s, c: s["T37"]["change_request"]["next_round_plan"][1].update(depends_on=[]),
        }
        for name, mutate in changes.items():
            with self.subTest(case=name):
                wrong = deepcopy(original)
                mutate(wrong, wrong["candidates"][2])
                with patch.object(runner, "evaluate_lift_study", return_value=wrong):
                    report = runner.run_study(self.out, root=self.root)
                self.assertEqual(report["status"], "BLOCKED")
                self.assertNotIn("study", report)
                for filename in ("evidence_matrix.json", "decision.json", "next_round_plan.json", "mutation_feedback.json"):
                    artifact = runner.read_json(self.out / filename)
                    self.assertEqual(artifact["status"], "BLOCKED")
                    self.assertNotIn("result", artifact)

    def test_pose_review_requires_the_pinned_archive_and_does_not_replace_the_formula_only_path(self):
        import data_revalidation as data
        lock = data.load_lock()
        for name in [*lock["repository_files"], data.LOCK.relative_to(ROOT), "framework/tools/data_revalidation.py"]:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        result = runner.run_study(self.out, root=self.root, review_pose=True)
        self.assertEqual(result["status"], "CONDITIONAL_ARITHMETIC_READY", result["errors"])
        self.assertTrue(result["input_validation"]["projection_checks"]["seat_datum_unverified"])
        path = self.root / "framework/cad/p08-pose/pose_chain.json"
        path.write_text(path.read_text().replace('"disc_lift_mm": 57', '"disc_lift_mm": 50'))
        stale = runner.run_study(self.out, root=self.root, review_pose=True)
        self.assertIn("POSE_RECORD_MISSING_OR_CHANGED", stale["errors"][0])
        self.assertNotIn("result", runner.read_json(self.out / "decision.json"))
        path.unlink()
        self.assertEqual(runner.run_study(self.out, root=self.root, review_pose=True)["status"], "BLOCKED")
        self.assertEqual(runner.run_study(self.out, root=self.root)["status"], "CONDITIONAL_ARITHMETIC_READY")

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
