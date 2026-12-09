"""Counterexamples for research data; no proof engine or solver is executed."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from research_formula_contract import contract_audit


def fixture():
    # Synthetic caller receipts. They do not authenticate files or qualify a valve.
    data = {
        "D": (.2, "m", "nominal_diameter"),
        "Q_target": (100., "m3/h", "target_volumetric_flow"),
        "lift": (57., "mm", "imposed_axial_lift"),
        "rho": (1024.9109328963, "kg/m3", "density"),
        "nu": (1.0504609627009073e-6, "m2/s", "kinematic_viscosity"),
        "mu": (.0010766289252529323, "Pa*s", "dynamic_viscosity"),
        "T": (20., "degC", "fluid_temperature"),
        "S": (35., "g/kg", "mass_salinity"),
        "p_abs": (101325., "Pa", "property_reference_absolute_pressure"),
        "K_limit": (6., "1", "research_loss_coefficient_limit"),
    }
    candidate = {
        "schema": "valve.research_formula/v1", "model_id": "522-35.4179",
        "geometry_revision": "synthetic-geometry-v1", "study_id": "synthetic-held-open-v1",
        "domain": {"medium": "seawater", "flow_model": "constant_density_incompressible",
                   "pose_mode": "fixed_held_open", "reference_area": "nominal_circle",
                   "pressure_definition": "area_mean_static_port_to_port_including_extensions"},
        "source_refs": {"r1": "a" * 64}, "quantities": {}, "observations": None,
    }
    for key, (value, unit, role) in data.items():
        candidate["quantities"][key] = {"value": value, "unit": unit, "role": role,
                                        "basis": "source", "source_id": "r1"}
    evidence = {"r1": {"identity_status": "BYTES_VERIFIED", "sha256": "a" * 64,
                       "semantic_status": "SOURCE_FIELDS_REVIEWED",
                       **{key: deepcopy(candidate[key]) for key in ("model_id", "geometry_revision", "study_id", "domain")},
                       "quantities": {key: {field: value[field] for field in ("value", "unit", "role")}
                                      for key, value in candidate["quantities"].items()}}}
    return candidate, evidence


def observed_fixture():
    candidate, evidence = fixture()
    fingerprint = contract_audit(candidate, evidence)["input_contract_sha256"]
    obs = {**{key: candidate[key] for key in ("model_id", "geometry_revision", "study_id")},
           "input_contract_sha256": fingerprint, "window_id": "synthetic-window-1",
           "pressure_reference_id": "common-solver-pressure-datum",
           "pressure_definition": candidate["domain"]["pressure_definition"],
           "flow_reference": "outlet", "source_id": "obs", "quantities": {
               "p_in": {"value": -1., "unit": "m2/s2", "role": "inlet_area_mean_static_kinematic_pressure"},
               "p_out": {"value": -2., "unit": "m2/s2", "role": "outlet_area_mean_static_kinematic_pressure"},
               "Q_in": {"value": -.02, "unit": "m3/s", "role": "inlet_outward_volumetric_flux"},
               "Q_out": {"value": .02, "unit": "m3/s", "role": "outlet_outward_volumetric_flux"},
           }}
    candidate["source_refs"]["obs"] = "b" * 64
    candidate["observations"] = obs
    evidence["obs"] = {"identity_status": "BYTES_VERIFIED", "sha256": "b" * 64,
                       "semantic_status": "SOURCE_FIELDS_REVIEWED",
                       "numerical_quality_status": "ACCEPTED_FOR_DERIVATION",
                       **{key: deepcopy(candidate[key]) for key in ("model_id", "geometry_revision", "study_id", "domain")},
                       "observation_metadata": {key: value for key, value in obs.items() if key not in ("source_id", "quantities")},
                       "quantities": deepcopy(obs["quantities"])}
    return candidate, evidence


class ResearchFormulaContractTests(unittest.TestCase):
    def test_baseline_is_limit_conversion_not_a_pressure_solution(self):
        candidate, evidence = fixture()
        before = deepcopy((candidate, evidence))
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "SOURCE_BOUND_ARITHMETIC")
        self.assertAlmostEqual(result["reference"]["reference_velocity_m_s"], .8841941282883075)
        self.assertAlmostEqual(result["reference"]["limit_equivalent_dp_Pa"], 2403.82382, places=4)
        self.assertIsNone(result["actual_dp_Pa"])
        self.assertIsNone(result["actual_K"])
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN")
        self.assertFalse(result["physical_validated"])
        self.assertFalse(result["solver_started"])
        self.assertEqual((candidate, evidence), before)

    def test_equivalent_units_preserve_reference_values(self):
        candidate, evidence = fixture()
        expected = contract_audit(candidate, evidence)["reference"]
        for name, value, unit in [("D", 200., "mm"), ("Q_target", 100./3.6, "L/s"),
                                  ("rho", 1.0249109328963, "g/cm3"), ("T", 293.15, "K"),
                                  ("S", .035, "kg/kg"), ("p_abs", .101325, "MPa"),
                                  ("mu", 1.0766289252529323, "mPa*s")]:
            candidate["quantities"][name].update(value=value, unit=unit)
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "SOURCE_BOUND_ARITHMETIC")
        for key, value in expected.items():
            self.assertAlmostEqual(result["reference"][key], value)

    def test_missing_identity_does_not_promote_conditional_arithmetic(self):
        candidate, evidence = fixture()
        result = contract_audit(candidate)
        self.assertEqual(result["status"], "CONDITIONAL_ARITHMETIC")
        self.assertIsNotNone(result["reference"])
        self.assertEqual(result["source_identity_status"], "NOT_VERIFIED")
        evidence["r1"]["identity_status"] = "LISTED"
        self.assertEqual(contract_audit(candidate, evidence)["status"], "CONDITIONAL_ARITHMETIC")

    def test_byte_identity_does_not_establish_semantic_review(self):
        candidate, evidence = fixture()
        evidence["r1"].pop("semantic_status")
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["source_identity_status"], "BYTES_VERIFIED_BY_CALLER")
        self.assertEqual(result["semantic_status"], "NOT_REVIEWED")
        self.assertEqual(result["status"], "CONDITIONAL_ARITHMETIC")

    def test_source_hash_context_and_values_must_agree(self):
        for change, expected in [(lambda e: e["r1"].update(sha256="c"*64), "SOURCE_HASH_MISMATCH"),
                                 (lambda e: e["r1"].update(geometry_revision="another-valve"), "SOURCE_CONTEXT_MISMATCH"),
                                 (lambda e: e["r1"]["quantities"]["rho"].update(value=998.), "SOURCE_VALUE_MISMATCH")]:
            candidate, evidence = fixture()
            change(evidence)
            result = contract_audit(candidate, evidence)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertTrue(any(expected in error for error in result["errors"]))

    def test_parameter_change_requires_an_explicit_assumption(self):
        candidate, evidence = fixture()
        candidate["quantities"]["Q_target"]["value"] = 80.
        self.assertEqual(contract_audit(candidate, evidence)["status"], "BLOCKED")
        candidate["quantities"]["Q_target"].update(basis="research_assumption", reason="bounded flow sensitivity")
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "SOURCE_CONTEXT_BOUND_CONDITIONAL_ARITHMETIC")
        self.assertEqual(result["semantic_status"], "SOURCE_CONTEXT_REVIEWED_ASSUMPTIONS_EXPLICIT")
        self.assertEqual(result["parameter_status"], "research_assumption")
        self.assertIn("Q_target", result["research_assumptions"])
        self.assertAlmostEqual(result["reference"]["limit_equivalent_dp_Pa"], 2403.82382*.8**2, places=4)
        self.assertIsNone(result["actual_K"])

    def test_roles_cannot_be_repaired_by_equal_dimensions(self):
        for name, role in [("D", "radius"), ("p_abs", "design_pressure"),
                           ("Q_target", "actual_volumetric_flow"), ("K_limit", "Kv")]:
            candidate, evidence = fixture()
            candidate["quantities"][name]["role"] = role
            result = contract_audit(candidate, evidence)
            self.assertEqual(result["status"], "BLOCKED")

    def test_changed_temperature_cannot_reuse_sourced_density_from_old_state(self):
        candidate, evidence = fixture()
        candidate["quantities"]["T"].update(value=30., basis="research_assumption", reason="temperature sensitivity")
        result = contract_audit(candidate, evidence)
        self.assertIn("SOURCE_PROPERTY_STATE_MISMATCH:rho:T", result["errors"])
        self.assertIsNone(result["reference"])
        # An explicitly hypothetical constant-property calculation is permitted,
        # while all retained properties are openly identified as assumptions.
        for name in ("rho", "nu", "mu"):
            candidate["quantities"][name].update(basis="research_assumption", reason="constant-property mathematical sensitivity only")
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "SOURCE_CONTEXT_BOUND_CONDITIONAL_ARITHMETIC")
        self.assertTrue({"rho", "nu", "mu", "T"} <= set(result["research_assumptions"]))
        self.assertFalse(result["physical_validated"])

    def test_assumptions_with_matching_baseline_values_do_not_claim_source_fields(self):
        candidate, evidence = fixture()
        for quantity in candidate["quantities"].values():
            quantity.update(basis="research_assumption", reason="hypothetical constant-parameter study")
        # Identity and reviewed context remain, but no field values were reviewed.
        evidence["r1"]["quantities"] = {}
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["changed_from_baseline"], [])
        self.assertEqual(result["status"], "SOURCE_CONTEXT_BOUND_CONDITIONAL_ARITHMETIC")
        self.assertEqual(result["semantic_status"], "SOURCE_CONTEXT_REVIEWED_ASSUMPTIONS_EXPLICIT")
        self.assertEqual(set(result["declared_research_assumptions"]), set(candidate["quantities"]))
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN")
        self.assertFalse(result["physical_validated"])

    def test_sourced_properties_require_reviewed_state_and_not_just_hash(self):
        candidate, evidence = fixture()
        del evidence["r1"]["quantities"]["T"]
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "CONDITIONAL_ARITHMETIC")
        self.assertIn("SOURCE_PROPERTY_STATE_NOT_REVIEWED:r1:T", result["holds"])

    def test_nonfinite_boolean_zero_and_domain_errors(self):
        bad = [("D", 0), ("D", -1), ("Q_target", True), ("Q_target", "100"),
               ("rho", float("nan")), ("rho", float("inf")), ("D", 10**1000),
               ("T", -273.15), ("S", -1), ("p_abs", 0), ("K_limit", 0)]
        for name, value in bad:
            with self.subTest(name=name, value=str(value)[:20]):
                candidate, evidence = fixture()
                candidate["quantities"][name]["value"] = value
                self.assertEqual(contract_audit(candidate, evidence)["status"], "BLOCKED")
        candidate, evidence = fixture()
        candidate["quantities"]["nu"].update(value=.001, basis="research_assumption", reason="deliberately wrong viscosity")
        self.assertIn("INCONSISTENT_MU_RHO_NU", contract_audit(candidate, evidence)["errors"])

    def test_supplied_proof_and_physical_flags_cannot_upgrade_status(self):
        candidate, evidence = fixture()
        candidate.update(formal_proof={"status": "VERIFIED"}, physical_validated=True, solver_started=True)
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN")
        self.assertFalse(result["physical_validated"])
        self.assertFalse(result["solver_started"])

    def test_negative_kinematic_pressures_and_actual_flow_denominator(self):
        candidate, evidence = observed_fixture()
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "SOURCE_BOUND_ARITHMETIC")
        self.assertAlmostEqual(result["actual_dp_Pa"], 1024.9109328963)
        self.assertAlmostEqual(result["actual_Q_m3s"], .02)
        expected = 2. / (.02 / (math.pi * .1**2))**2
        self.assertAlmostEqual(result["actual_K"], expected)
        self.assertNotAlmostEqual(result["actual_K"], 2. / (100./3600./(math.pi*.1**2))**2)
        self.assertEqual(result["formal_proof"]["status"], "NOT_RUN")
        self.assertFalse(result["physical_validated"])

    def test_pressure_units_and_role_reject_pa_or_hydrostatic_field(self):
        for field, value in [("unit", "Pa"), ("role", "p_rgh"), ("role", "inlet_absolute_pressure")]:
            candidate, evidence = observed_fixture()
            candidate["observations"]["quantities"]["p_in"][field] = value
            result = contract_audit(candidate, evidence)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertIsNone(result["actual_dp_Pa"])

    def test_observation_needs_same_input_revision_and_common_window(self):
        for change in [lambda o: o.update(input_contract_sha256="f"*64),
                       lambda o: o.update(geometry_revision="different-geometry"),
                       lambda o: o["quantities"]["p_out"].update(window_id="another-window"),
                       lambda o: o["quantities"]["p_out"].update(pressure_reference_id="different-zero")]:
            candidate, evidence = observed_fixture()
            change(candidate["observations"])
            result = contract_audit(candidate, evidence)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertIsNone(result["actual_K"])

    def test_unaccepted_or_unloaded_observations_are_not_actual_results(self):
        candidate, evidence = observed_fixture()
        evidence["obs"]["numerical_quality_status"] = "NOT_CONVERGED"
        result = contract_audit(candidate, evidence)
        self.assertEqual(result["status"], "CONDITIONAL_ARITHMETIC")
        self.assertIsNone(result["actual_K"])
        del evidence["obs"]
        self.assertIsNone(contract_audit(candidate, evidence)["actual_dp_Pa"])

    def test_wrong_flux_sign_is_not_silently_abs_corrected(self):
        candidate, evidence = observed_fixture()
        for record in (candidate["observations"], evidence["obs"]):
            record["quantities"]["Q_in"]["value"] = .02
        result = contract_audit(candidate, evidence)
        self.assertIn("OBSERVATION_FORWARD_OUTWARD_FLUX_SIGNS_REQUIRED", result["errors"])
        self.assertIsNone(result["actual_K"])


if __name__ == "__main__":
    unittest.main()
