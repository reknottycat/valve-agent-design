"""Pure, bounded lift-proxy research; no files, proof engine or solver are run.

The caller authenticates the frozen contract and theory card from actual bytes.
This module checks their declared physical roles and concrete instances, evaluates
conditional arithmetic, and records the consequences of changing one parameter.
No input JSON assertion can confer source, Lean, geometry or product acceptance.
The general Lean model certificate is attached by the separate trusted runner;
each concrete instance still gets its own parameter fingerprint and domain check.
"""

from copy import deepcopy
from fractions import Fraction
import hashlib
import json
import math

from research_formula_contract import contract_audit


SCOPE = "fixed_held_open_ideal_circular_curtain"
TASK_SCOPE = "lift_proxy_research"
THEOREM_IDS = [
    "ValveLift.boreArea_positive",
    "ValveLift.curtainArea_nonnegative",
    "ValveLift.areaRatio_identity",
    "ValveLift.equalArea_threshold",
    "ValveLift.curtainArea_monotone",
    "ValveLift.equalArea_ratio_one",
]
PROXY = {
    "reference_diameter_role": "nominal_diameter",
    "curtain_diameter_role": "ideal_curtain_diameter",
    "equality_basis": "research_assumption",
    "equality": "D_curtain = D_reference",
    "curtain_gap_basis": "imposed_axial_lift_proxy",
    "measured": False,
}
LIFT_INVALIDATED = [
    "posed_CAD", "fluid_domain", "mesh", "flow_solution", "pressure_observations",
    "actual_K", "fluid_forces", "contact_and_clearance_results",
]
FLOW_INVALIDATED = [
    "flow_boundary_conditions", "flow_solution", "pressure_observations",
    "actual_K", "fluid_forces",
]


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _finite_positive(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value)) and value > 0
    except (OverflowError, ValueError):
        return False


def _empty_result():
    return {
        "schema": "valve.lift_research_result/v1",
        "scope": SCOPE,
        "status": "BLOCKED",
        "method": "deterministic_parameter_enumeration",
        "errors": [],
        "parent": None,
        "candidates": [],
        "controls": [],
        "feedback": [],
        "theorem_ids_required": list(THEOREM_IDS),
        "formal_proof": {"status": "NOT_RUN_BY_CORE", "engine": None},
        "source_identity_status": "CALLER_BYTE_VERIFICATION_REQUIRED",
        "physical_validated": False,
        "manufacturing_authorized": False,
        "solver_started": False,
        "operator_paused": True,
        "actual_dp_Pa": None,
        "actual_K": None,
        "actual_Q_m3s": None,
        "T35": {"task_id": "T35", "scope": TASK_SCOPE,
                "production_task_status": "NOT_COMPLETED", "evidence": []},
        "T36": {"task_id": "T36", "scope": TASK_SCOPE,
                "research_decision": "HOLD", "product_decision": "HOLD",
                "production_task_status": "NOT_COMPLETED", "selected_candidate_id": None,
                "optimality_claim": False},
        "T37": {"task_id": "T37", "scope": TASK_SCOPE,
                "production_task_status": "NOT_COMPLETED", "execution_status": "PLAN_ONLY",
                "operator_paused": True, "change_request": None},
        "limitations": [
            "D_reference is nominal DN; D_curtain = D_reference is an explicit proxy assumption, not a measured identity.",
            "The imposed axial lift is used as an ideal curtain height; the actual seat gap and minimum flow section are unverified.",
            "The search envelope is a research bound, not a certified mechanical travel limit.",
            "A geometric area screen establishes neither pressure loss nor optimal lift, natural opening, strength, or product compliance.",
            "These scoped T35/T36/T37 receipts do not complete the production task graph or its missing dependencies.",
            "Quantity-role and instance checks are Python checks; only the separate Lean receipt can establish the listed mathematical theorems.",
        ],
    }


def _check_untrusted_assertions(record, label, errors):
    for key in ("formal_proof", "source_evidence"):
        if key in record:
            errors.append("UNTRUSTED_VERIFICATION_ASSERTION:" + label + ":" + key)
    for key in ("physical_validated", "manufacturing_authorized", "solver_started"):
        if record.get(key):
            errors.append("UNTRUSTED_VERIFICATION_ASSERTION:" + label + ":" + key)
    if record.get("source_identity_status") not in (None, "NOT_VERIFIED"):
        errors.append("UNTRUSTED_VERIFICATION_ASSERTION:" + label + ":source_identity_status")


def _impact(changed):
    if changed == ["lift"]:
        return {
            "changed_quantities": changed,
            "invalidate": list(LIFT_INVALIDATED),
            "reusable_under_unchanged_inputs": ["fluid_properties", "nominal_reference_area",
                                                "reference_velocity", "reference_Re", "reference_dynamic_pressure"],
            "recompute_reference": ["ideal_curtain_area", "ideal_area_ratio"],
            "geometry_reuse": False,
            "qualified_mesh_available": False,
        }
    if changed == ["Q_target"]:
        return {
            "changed_quantities": changed,
            "invalidate": list(FLOW_INVALIDATED),
            "reusable_under_unchanged_inputs": ["parent_CAD_geometry", "fluid_domain_geometry",
                                                "fluid_properties", "nominal_reference_area", "ideal_curtain_area"],
            "recompute_reference": ["reference_velocity", "reference_Re", "reference_dynamic_pressure",
                                    "limit_equivalent_dp"],
            "geometry_reuse": True,
            "qualified_mesh_available": False,
        }
    return {
        "changed_quantities": [], "invalidate": [],
        "reusable_under_unchanged_inputs": ["archived_parent_inputs_only"],
        "recompute_reference": [], "geometry_reuse": True,
        "qualified_mesh_available": False,
    }


def instance_contract(base, changed, lift_mm, flow_m3_h, fingerprint):
    """Bind a proposal to its arithmetic context without assigning new CAD."""
    candidate = deepcopy(base)
    if "lift" in changed:
        candidate["quantities"]["lift"].update(
            value=float(lift_mm), unit="mm", basis="research_assumption",
            reason="Bounded imposed-lift proposal; physical seat gap and CAD are not generated or validated.")
    if "Q_target" in changed:
        candidate["quantities"]["Q_target"].update(
            value=float(flow_m3_h), unit="m3/h", basis="research_assumption",
            reason="Flow sensitivity control at unchanged archived parent pose; not an observed flow.")
    candidate["study_id"] = base["study_id"] + "/lift-proxy-" + fingerprint[:20]
    if "lift" in changed:
        candidate["geometry_revision"] = "UNBUILT_PROPOSAL:" + fingerprint
    return candidate


def _instance(base, base_audit, proxy, lift_mm, flow_m3_h, envelope_mm, theory_hash):
    normalized_base = base_audit["normalized_quantities"]
    original_lift = normalized_base["lift"]["value"]
    original_flow = normalized_base["Q_target"]["value"]
    lift_m = float(Fraction(str(lift_mm)) / 1000)
    flow_m3_s = float(Fraction(str(flow_m3_h)) / 3600)
    changed = []
    if lift_m != original_lift:
        changed.append("lift")
    if flow_m3_s != original_flow:
        changed.append("Q_target")
    parameter_values = {name: {"value": row["value"], "unit": row["unit"], "role": row["role"]}
                        for name, row in normalized_base.items()}
    parameter_values["lift"]["value"] = lift_m
    parameter_values["Q_target"]["value"] = flow_m3_s
    fingerprint = _digest({
        "model_id": base["model_id"], "domain": base["domain"], "quantities": parameter_values,
        "source_refs": base["source_refs"], "parent_geometry_revision": base["geometry_revision"],
        "proxy": proxy,
    })
    candidate_id = "lift-proxy-" + fingerprint[:20]
    candidate = instance_contract(base, changed, lift_mm, flow_m3_h, fingerprint)
    audit = contract_audit(candidate)
    if not audit["contract_valid"]:
        raise ValueError("CANDIDATE_ARITHMETIC_REJECTED:" + ",".join(audit["errors"]))
    diameter = audit["normalized_quantities"]["D"]["value"]
    diameter_fraction = Fraction(str(diameter))
    height_fraction = Fraction(str(lift_mm)) / 1000
    ratio_fraction = 4 * height_fraction / diameter_fraction
    bore_area = math.pi * diameter**2 / 4
    curtain_area = math.pi * diameter * lift_m
    if not all(math.isfinite(x) and x > 0 for x in (bore_area, curtain_area, float(ratio_fraction))):
        raise ValueError("CANDIDATE_GEOMETRIC_NUMERIC_RANGE_UNSUPPORTED")
    return {
        "candidate_id": candidate_id,
        "parent_candidate_id": None,
        "study_id": candidate["study_id"],
        "parent_study_id": base["study_id"],
        "parameter_sha256": fingerprint,
        "theory_sha256": theory_hash,
        "is_parent": not changed,
        "parent_geometry_revision": base["geometry_revision"],
        "geometry_revision": None if "lift" in changed else base["geometry_revision"],
        "proposed_geometry_revision": None,
        "geometry_status": "NOT_GENERATED" if "lift" in changed else "ARCHIVED_PARENT_NOT_REVALIDATED",
        "arithmetic_context_geometry_id": candidate["geometry_revision"],
        "normalized_parameters": parameter_values,
        "lift_mm": float(lift_mm),
        "flow_m3_h": float(flow_m3_h),
        "admissibility": {
            "status": "CONCRETE_PROXY_INSTANCE_ADMISSIBLE",
            "checks": {"D_positive_finite": diameter > 0,
                       "lift_positive_finite": lift_m > 0,
                       "within_research_envelope": float(lift_mm) <= envelope_mm,
                       "nominal_reference_role_checked": True,
                       "same_diameter_proxy_declared": True,
                       "bore_area_nonzero": bore_area > 0},
            "domain_scope": "Declared ideal proxy only; physical applicability remains unvalidated.",
        },
        "geometric_reference": {
            "bore_area_m2": bore_area,
            "ideal_curtain_area_m2": curtain_area,
            "ideal_area_ratio": float(ratio_fraction),
            "ideal_area_ratio_fraction": str(ratio_fraction),
            "equal_ideal_area_lift_mm": float(diameter_fraction * 250),
            "meets_ideal_area_screen": ratio_fraction >= 1,
            "screen_basis": "Exact rational ratio of declared decimal SI inputs; not a physical flow constraint.",
        },
        "flow_reference": deepcopy(audit["reference"]),
        "arithmetic_status": audit["status"],
        "arithmetic_input_sha256": audit["input_contract_sha256"],
        "source_holds": list(audit["holds"]),
        "theorem_ids_required": list(THEOREM_IDS),
        "formal_proof_status": "EXTERNAL_MODEL_CERTIFICATE_REQUIRED",
        "change_impact": _impact(changed),
        "actual_dp_Pa": None, "actual_K": None, "actual_Q_m3s": None,
        "physical_validated": False, "manufacturing_authorized": False, "solver_started": False,
    }


def evaluate_lift_study(base_contract, theory_card):
    """Evaluate declared candidates without granting source or proof acceptance.

    Invalid input returns ``status=BLOCKED`` with errors. A successful result is
    only ``CONDITIONALLY_EVALUATED``. The caller must independently verify actual
    source bytes and the immutable theory/Lean interface before attaching their
    receipts. Observation inheritance is rejected, including a fabricated pass.
    """
    result = _empty_result()
    errors = result["errors"]
    if not isinstance(base_contract, dict) or not isinstance(theory_card, dict):
        errors.append("CONTRACT_AND_THEORY_RECORDS_REQUIRED")
        return result
    _check_untrusted_assertions(base_contract, "contract", errors)
    _check_untrusted_assertions(theory_card, "theory", errors)
    if base_contract.get("observations") is not None:
        errors.append("OBSERVATION_INHERITANCE_FORBIDDEN")
    if theory_card.get("schema") != "valve.lift_theory/v1":
        errors.append("UNSUPPORTED_THEORY_SCHEMA")
    if theory_card.get("scope") != SCOPE:
        errors.append("UNSUPPORTED_THEORY_SCOPE")
    if theory_card.get("model_id") != "522-35.4179" or theory_card.get("model_id") != base_contract.get("model_id"):
        errors.append("THEORY_MODEL_MISMATCH")
    proxy = theory_card.get("proxy")
    if not isinstance(proxy, dict):
        errors.append("EXPLICIT_PROXY_REQUIRED")
    else:
        for key, expected in PROXY.items():
            if proxy.get(key) != expected or (key == "measured" and proxy.get(key) is not False):
                errors.append("PROXY_SEMANTIC_MISMATCH:" + key)
        if not isinstance(proxy.get("reason"), str) or not proxy["reason"].strip():
            errors.append("PROXY_ASSUMPTION_REASON_REQUIRED")
    search = theory_card.get("search")
    if not isinstance(search, dict):
        errors.append("SEARCH_RECORD_REQUIRED")
        return result
    lifts = search.get("lift_candidates_mm")
    envelope = search.get("upper_research_envelope_mm")
    control_flow = search.get("flow_control_m3_h")
    if not _finite_positive(envelope):
        errors.append("POSITIVE_FINITE_RESEARCH_ENVELOPE_REQUIRED")
    if not _finite_positive(control_flow):
        errors.append("POSITIVE_FINITE_CONTROL_FLOW_REQUIRED")
    if (isinstance(search.get("area_ratio_screen"), bool)
            or search.get("area_ratio_screen") != 1.0):
        errors.append("ONLY_EQUAL_IDEAL_AREA_SCREEN_SUPPORTED")
    if not isinstance(lifts, list) or not lifts:
        errors.append("NONEMPTY_LIFT_CANDIDATES_REQUIRED")
    else:
        if any(not _finite_positive(value) for value in lifts):
            errors.append("POSITIVE_FINITE_LIFT_CANDIDATES_REQUIRED")
        elif len(set(lifts)) != len(lifts):
            errors.append("DUPLICATE_LIFT_CANDIDATES")
        elif _finite_positive(envelope) and any(value > envelope for value in lifts):
            errors.append("CANDIDATE_OUTSIDE_RESEARCH_ENVELOPE")
    if errors:
        return result
    try:
        base_audit = contract_audit(base_contract)
    except (ValueError, TypeError, OverflowError) as exc:
        errors.append("BASE_RECORD_INVALID:" + str(exc))
        return result
    if not base_audit["contract_valid"]:
        errors.extend("BASE:" + error for error in base_audit["errors"])
        return result
    normalized = base_audit["normalized_quantities"]
    base_lift_mm = normalized["lift"]["value"] * 1000
    base_flow_m3_h = normalized["Q_target"]["value"] * 3600
    if base_lift_mm > envelope:
        errors.append("PARENT_LIFT_OUTSIDE_RESEARCH_ENVELOPE")
    if base_lift_mm not in lifts:
        errors.append("PARENT_LIFT_MUST_BE_PRESERVED")
    if float(control_flow) == base_flow_m3_h:
        errors.append("FLOW_CONTROL_MUST_CHANGE_TARGET_FLOW")
    if errors:
        return result
    try:
        theory_hash = _digest(theory_card)
        parent = _instance(base_contract, base_audit, proxy, base_lift_mm, base_flow_m3_h, float(envelope), theory_hash)
        candidates = [
            _instance(base_contract, base_audit, proxy, float(lift), base_flow_m3_h, float(envelope), theory_hash)
            for lift in sorted(lifts)
        ]
        control = _instance(base_contract, base_audit, proxy, base_lift_mm, float(control_flow), float(envelope), theory_hash)
    except (ValueError, OverflowError, TypeError) as exc:
        errors.append("INSTANCE_EVALUATION_REJECTED:" + str(exc))
        return result
    for item in candidates + [control]:
        if not item["is_parent"]:
            item["parent_candidate_id"] = parent["candidate_id"]
    # A height-only mutation cannot change the reference velocity or Reynolds
    # number. Violation is feedback to the model implementation, not a new fit.
    if any(item["flow_reference"] != parent["flow_reference"] for item in candidates):
        errors.append("MODEL_FEEDBACK:LIFT_CHANGED_FIXED_FLOW_REFERENCE")
        return result
    eligible = [item for item in candidates if item["geometric_reference"]["meets_ideal_area_screen"]]
    selected = min(eligible, key=lambda item: item["lift_mm"]) if eligible else None
    new_proposal = selected is not None and not selected["is_parent"]
    result.update(status="CONDITIONALLY_EVALUATED", parent=parent,
                  candidates=candidates, controls=[{"control_type": "FLOW_SENSITIVITY", **control}],
                  theory_sha256=theory_hash)
    result["feedback"] = [
        {"type": "GEOMETRIC_SCREEN", "candidate_id": item["candidate_id"],
         "lift_mm": item["lift_mm"],
         "result": "MEETS_IDEAL_SCREEN" if item["geometric_reference"]["meets_ideal_area_screen"] else "BELOW_IDEAL_SCREEN",
         "next_layer": "geometry_semantics",
         "actual_pressure_loss_inferred": False}
        for item in candidates
    ]
    result["T35"]["evidence"] = [
        {"layer": "source_identity", "status": "CALLER_BYTE_VERIFICATION_REQUIRED"},
        {"layer": "physical_semantics", "status": "DECLARATIONS_STRUCTURALLY_CHECKED_ASSUMPTIONS_EXPLICIT"},
        {"layer": "conditional_arithmetic", "status": "EVALUATED", "candidate_count": len(candidates)},
        {"layer": "Lean_model_theorems", "status": "EXTERNAL_MODEL_CERTIFICATE_REQUIRED", "theorem_ids": list(THEOREM_IDS)},
        {"layer": "concrete_proxy_instances", "status": "CHECKED", "count": len(candidates) + 1},
        {"layer": "physical_validation", "status": "NOT_VALIDATED"},
    ]
    result["T35"]["production_dependencies_completed"] = False
    result["T36"].update(
        research_decision="ITERATE" if new_proposal else "HOLD",
        selected_candidate_id=selected["candidate_id"] if selected else None,
        retains_parent=selected is not None and selected["is_parent"],
        selection_rule="Minimum sampled lift meeting the ideal equal-area screen; geometric screening only.",
        next_action="CHECK_REFERENCE_GEOMETRY_AND_GAP_MAPPING" if selected else "REVIEW_RESEARCH_CANDIDATE_ENVELOPE",
        reason=("The existing parent is the minimum sampled candidate meeting the ideal screen; retain it without a synthetic mutation."
                if selected is not None and selected["is_parent"] else
                "No accepted pressure-loss, natural-opening, clearance or structural evidence exists for this proposal."),
    )
    if new_proposal:
        result["T37"]["change_request"] = {
            "parent_candidate_id": parent["candidate_id"], "candidate_id": selected["candidate_id"],
            "parameter_patch": [{"quantity": "lift", "from": parent["lift_mm"],
                                 "to": selected["lift_mm"], "unit": "mm", "basis": "research_assumption"}],
            "change_impact": deepcopy(selected["change_impact"]),
            "next_round_plan": [
                {"id": "geometry_semantics", "depends_on": [], "status": "NEEDED",
                 "action": "Establish actual curtain diameter, seat-gap mapping, travel and interference constraints."},
                {"id": "candidate_CAD", "depends_on": ["geometry_semantics"], "status": "NOT_STARTED_PAUSED"},
                {"id": "fluid_domain", "depends_on": ["candidate_CAD"], "status": "NOT_STARTED_PAUSED"},
                {"id": "mesh_quality", "depends_on": ["fluid_domain"], "status": "NOT_STARTED_PAUSED"},
                {"id": "pressure_and_flow", "depends_on": ["mesh_quality"], "status": "NOT_STARTED_PAUSED"},
                {"id": "force_and_structure", "depends_on": ["candidate_CAD", "pressure_and_flow"], "status": "NOT_STARTED_PAUSED"},
            ],
            "quality_gate_policy": "RETAIN_EXISTING_GATES_AND_OPERATOR_PAUSE",
        }
    return result
