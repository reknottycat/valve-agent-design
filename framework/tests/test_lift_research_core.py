"""Counterexamples and change-propagation checks for the ideal lift proxy."""

from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from lift_research_core import evaluate_lift_study


def fixture():
    # This is the existing immutable research input, not a generated test oracle.
    baseline = json.loads((Path(__file__).resolve().parents[1]
                           / "evidence/data-revalidation/v1.0.0/study.contract.json").read_text())
    card = {
        "schema": "valve.lift_theory/v1", "model_id": "522-35.4179",
        "scope": "fixed_held_open_ideal_circular_curtain",
        "proxy": {"reference_diameter_role": "nominal_diameter",
                  "curtain_diameter_role": "ideal_curtain_diameter",
                  "equality_basis": "research_assumption", "equality": "D_curtain = D_reference",
                  "reason": "A shared nominal diameter defines the ideal proxy; actual seat diameter is unverified.",
                  "curtain_gap_basis": "imposed_axial_lift_proxy", "measured": False},
        "search": {"lift_candidates_mm": [40, 45, 50, 55, 57],
                   "upper_research_envelope_mm": 57, "area_ratio_screen": 1.0, "flow_control_m3_h": 80},
    }
    return baseline, card


class LiftResearchCoreTests(unittest.TestCase):
    def test_declared_proxy_has_threshold_but_never_physical_success(self):
        result = evaluate_lift_study(*fixture())
        self.assertEqual(result["status"], "CONDITIONALLY_EVALUATED")
        self.assertEqual(result["method"], "deterministic_parameter_enumeration")
        by_lift = {item["lift_mm"]: item for item in result["candidates"]}
        for lift, ratio in [(40, .8), (45, .9), (50, 1.), (55, 1.1), (57, 1.14)]:
            self.assertAlmostEqual(by_lift[lift]["geometric_reference"]["ideal_area_ratio"], ratio)
            self.assertEqual(by_lift[lift]["geometric_reference"]["meets_ideal_area_screen"], lift >= 50)
            self.assertIsNone(by_lift[lift]["actual_dp_Pa"])
            self.assertIsNone(by_lift[lift]["actual_K"])
            self.assertFalse(by_lift[lift]["physical_validated"])
            self.assertTrue(all(by_lift[lift]["admissibility"]["checks"].values()))
        self.assertEqual(result["T36"]["selected_candidate_id"], by_lift[50]["candidate_id"])
        self.assertEqual(result["T36"]["product_decision"], "HOLD")
        self.assertFalse(result["T36"]["optimality_claim"])
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN_BY_CORE")
        self.assertTrue(result["operator_paused"])
        self.assertFalse(result["solver_started"])
        for task in ("T35", "T36", "T37"):
            self.assertEqual(result[task]["production_task_status"], "NOT_COMPLETED")

    def test_parent_is_preserved_and_no_input_is_mutated(self):
        base, card = fixture()
        before = deepcopy((base, card))
        result = evaluate_lift_study(base, card)
        self.assertEqual((base, card), before)
        parent = result["parent"]
        self.assertEqual(parent["lift_mm"], 57)
        self.assertTrue(parent["is_parent"])
        self.assertEqual(parent["geometry_revision"], base["geometry_revision"])
        self.assertEqual(parent["geometry_status"], "ARCHIVED_PARENT_NOT_REVALIDATED")
        self.assertEqual([x["candidate_id"] for x in result["candidates"] if x["is_parent"]], [parent["candidate_id"]])

    def test_lift_change_invalidates_geometry_results_not_fixed_flow_references(self):
        result = evaluate_lift_study(*fixture())
        parent = result["parent"]
        for child in result["candidates"]:
            self.assertEqual(child["flow_reference"], parent["flow_reference"])
            if child["is_parent"]:
                continue
            self.assertNotEqual(child["parameter_sha256"], parent["parameter_sha256"])
            self.assertNotEqual(child["study_id"], parent["study_id"])
            self.assertEqual(child["parent_candidate_id"], parent["candidate_id"])
            self.assertIsNone(child["geometry_revision"])
            self.assertIsNone(child["proposed_geometry_revision"])
            self.assertEqual(child["geometry_status"], "NOT_GENERATED")
            self.assertIn("pressure_observations", child["change_impact"]["invalidate"])
            self.assertIn("mesh", child["change_impact"]["invalidate"])
            self.assertIn("contact_and_clearance_results", child["change_impact"]["invalidate"])
            self.assertIn("reference_Re", child["change_impact"]["reusable_under_unchanged_inputs"])

    def test_flow_control_reuses_pose_but_invalidates_solution(self):
        result = evaluate_lift_study(*fixture())
        control, parent = result["controls"][0], result["parent"]
        self.assertEqual(control["geometry_revision"], parent["geometry_revision"])
        self.assertEqual(control["geometric_reference"], parent["geometric_reference"])
        self.assertNotEqual(control["parameter_sha256"], parent["parameter_sha256"])
        self.assertEqual(control["change_impact"]["changed_quantities"], ["Q_target"])
        self.assertTrue(control["change_impact"]["geometry_reuse"])
        self.assertFalse(control["change_impact"]["qualified_mesh_available"])
        for key in ("reference_velocity_m_s", "reference_Re"):
            self.assertAlmostEqual(control["flow_reference"][key] / parent["flow_reference"][key], .8)
        self.assertAlmostEqual(control["flow_reference"]["reference_dynamic_pressure_Pa"]
                               / parent["flow_reference"]["reference_dynamic_pressure_Pa"], .64)
        self.assertIn("actual_K", control["change_impact"]["invalidate"])
        self.assertIsNone(control["actual_Q_m3s"])

    def test_equivalent_distance_units_preserve_mathematics(self):
        base, card = fixture()
        expected = evaluate_lift_study(base, card)
        base["quantities"]["D"].update(value=200., unit="mm")
        base["quantities"]["lift"].update(value=.057, unit="m")
        result = evaluate_lift_study(base, card)
        self.assertEqual(result["status"], "CONDITIONALLY_EVALUATED")
        self.assertEqual(result["parent"]["geometric_reference"], expected["parent"]["geometric_reference"])
        self.assertEqual(result["parent"]["parameter_sha256"], expected["parent"]["parameter_sha256"])

    def test_mm_value_mislabeled_as_metres_is_not_silently_reinterpreted(self):
        base, card = fixture()
        base["quantities"]["lift"]["unit"] = "m"
        result = evaluate_lift_study(base, card)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("PARENT_LIFT_OUTSIDE_RESEARCH_ENVELOPE", result["errors"])

    def test_invalid_actual_parameters_cannot_borrow_an_existential_witness(self):
        for key, value in [("D", 0), ("D", -1), ("D", math.nan), ("D", math.inf),
                           ("lift", 0), ("lift", -1), ("lift", True), ("Q_target", 0)]:
            with self.subTest(key=key, value=value):
                base, card = fixture()
                base["quantities"][key]["value"] = value
                result = evaluate_lift_study(base, card)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertFalse(result["candidates"])
                self.assertTrue(result["errors"])

    def test_roles_and_same_diameter_assumption_cannot_be_substituted(self):
        for key, value in [("reference_diameter_role", "radius"),
                           ("curtain_diameter_role", "measured_seat_diameter"),
                           ("equality_basis", "source"), ("equality", "D_curtain = 2 * D_reference"),
                           ("measured", True), ("measured", 0),
                           ("curtain_gap_basis", "measured_seat_gap")]:
            with self.subTest(key=key):
                base, card = fixture()
                card["proxy"][key] = value
                self.assertEqual(evaluate_lift_study(base, card)["status"], "BLOCKED")
        base, card = fixture()
        base["quantities"]["D"]["role"] = "radius"
        self.assertEqual(evaluate_lift_study(base, card)["status"], "BLOCKED")

    def test_missing_proxy_or_reason_is_rejected(self):
        base, card = fixture()
        card.pop("proxy")
        self.assertEqual(evaluate_lift_study(base, card)["status"], "BLOCKED")
        base, card = fixture()
        card["proxy"]["reason"] = " "
        self.assertIn("PROXY_ASSUMPTION_REASON_REQUIRED", evaluate_lift_study(base, card)["errors"])

    def test_bad_candidates_and_removed_parent_are_rejected(self):
        for lifts in ([], [0, 57], [-1, 57], [math.nan, 57], [True, 57], [58, 57],
                      [40, 50, 57, 57], [40, 50]):
            with self.subTest(lifts=lifts):
                base, card = fixture()
                card["search"]["lift_candidates_mm"] = lifts
                result = evaluate_lift_study(base, card)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertTrue(result["errors"])

    def test_old_observation_cannot_be_reused_by_any_mutation(self):
        base, card = fixture()
        base["observations"] = {"actual_dp_Pa": 100, "numerical_quality_status": "ACCEPTED_FOR_DERIVATION"}
        result = evaluate_lift_study(base, card)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("OBSERVATION_INHERITANCE_FORBIDDEN", result["errors"])
        self.assertIsNone(result["actual_dp_Pa"])

    def test_self_asserted_proof_and_source_receipts_cannot_grant_acceptance(self):
        for key, value in [("formal_proof", {"status": "VERIFIED"}),
                           ("source_evidence", {"identity_status": "BYTES_VERIFIED"}),
                           ("source_identity_status", "BYTES_VERIFIED"),
                           ("manufacturing_authorized", True), ("physical_validated", True)]:
            with self.subTest(key=key):
                base, card = fixture()
                card[key] = value
                result = evaluate_lift_study(base, card)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertEqual(result["formal_proof"]["status"], "NOT_RUN_BY_CORE")
                self.assertFalse(result["physical_validated"])

    def test_theory_and_instance_versions_have_distinct_responsibilities(self):
        base, card = fixture()
        first = evaluate_lift_study(base, card)
        card["proxy"]["reason"] += " Reviewed against the nominal reference declaration."
        second = evaluate_lift_study(base, card)
        self.assertNotEqual(first["theory_sha256"], second["theory_sha256"])
        self.assertNotEqual(first["parent"]["parameter_sha256"], second["parent"]["parameter_sha256"])
        self.assertEqual(len({x["parameter_sha256"] for x in second["candidates"] + second["controls"]}), 6)

    def test_mathematical_domain_change_is_not_silently_accepted(self):
        base, card = fixture()
        base["domain"]["pose_mode"] = "free_opening"
        self.assertEqual(evaluate_lift_study(base, card)["status"], "BLOCKED")
        base, card = fixture()
        card["search"]["area_ratio_screen"] = .8
        self.assertIn("ONLY_EQUAL_IDEAL_AREA_SCREEN_SUPPORTED", evaluate_lift_study(base, card)["errors"])

    def test_even_a_small_declared_lift_change_invalidates_parent_geometry(self):
        base, card = fixture()
        card["search"]["lift_candidates_mm"].append(56.9999999999999)
        result = evaluate_lift_study(base, card)
        self.assertEqual(result["status"], "CONDITIONALLY_EVALUATED")
        almost_parent = next(x for x in result["candidates"] if x["lift_mm"] == 56.9999999999999)
        self.assertFalse(almost_parent["is_parent"])
        self.assertIsNone(almost_parent["geometry_revision"])
        self.assertEqual(almost_parent["change_impact"]["changed_quantities"], ["lift"])

    def test_malformed_source_pin_record_cannot_crash_or_claim_a_verified_source(self):
        base, card = fixture()
        base["source_refs"]["flow_plan"] = {"invalid": math.nan}
        result = evaluate_lift_study(base, card)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(result["errors"])
        self.assertEqual(result["source_identity_status"], "CALLER_BYTE_VERIFICATION_REQUIRED")

    def test_only_parent_meeting_screen_cannot_create_a_self_edge(self):
        base, card = fixture()
        card["search"]["lift_candidates_mm"] = [40, 57]
        result = evaluate_lift_study(base, card)
        self.assertEqual(result["status"], "CONDITIONALLY_EVALUATED")
        self.assertEqual(result["T36"]["research_decision"], "HOLD")
        self.assertEqual(result["T36"]["selected_candidate_id"], result["parent"]["candidate_id"])
        self.assertTrue(result["T36"]["retains_parent"])
        self.assertEqual(result["T36"]["next_action"], "CHECK_REFERENCE_GEOMETRY_AND_GAP_MAPPING")
        self.assertIsNone(result["T37"]["change_request"])


if __name__ == "__main__":
    unittest.main()
