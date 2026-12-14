#!/usr/bin/env python3
"""Run the versioned, source-bound FormalGen-inspired lift-proxy trial.

This is bounded parameter research, not a CFD launcher or a product approval.
By default only inspect inputs and arithmetic. --verify-proof invokes the actual
locked Lean verifier; an input JSON cannot grant a proof status. Private standard
archive completeness is deliberately not a dependency of this mathematical task.
"""

from __future__ import annotations

import argparse
import ast
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from lift_research_core import evaluate_lift_study, instance_contract
from research_formula_contract import contract_audit


ROOT = Path(__file__).resolve().parents[2]
PACKET = Path("framework/evidence/formalgen-lift/v1.1.0")
FORMAL = Path("framework/formal/valve_lift")
# Set only after independent source/semantic/reference review, before execution.
LOCK_SHA256 = "23482754b6f6f48e680a52ee0affb677baabb596ada721675009496ab9895bdf"
THEOREMS = {
    "ValveLift.boreArea_positive", "ValveLift.curtainArea_nonnegative",
    "ValveLift.areaRatio_identity", "ValveLift.equalArea_threshold",
    "ValveLift.curtainArea_monotone", "ValveLift.equalArea_ratio_one",
}
OBLIGATIONS = dict(zip(
    ("ValveLift.boreArea_positive", "ValveLift.curtainArea_nonnegative", "ValveLift.areaRatio_identity",
     "ValveLift.equalArea_threshold", "ValveLift.curtainArea_monotone", "ValveLift.equalArea_ratio_one"),
    ("ValveLift.BoreAreaPositive", "ValveLift.CurtainAreaNonnegative", "ValveLift.AreaRatioIdentity",
     "ValveLift.EqualAreaThreshold", "ValveLift.CurtainAreaMonotone", "ValveLift.EqualAreaRatioOne"),
))
ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read_json(path):
    def reject_constant(value):
        raise ValueError("NONFINITE_JSON:" + value)
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject_constant)


def relative_file(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("INPUT_FILE_MISSING_OR_OUTSIDE_REPO:" + str(name))
    return path


def _literal_assignment(path, name):
    # Archived CAD/CFD modules have import side effects. Read syntax, never import.
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = [n for n in tree.body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    if len(found) != 1:
        raise ValueError("SOURCE_LITERAL_NOT_UNIQUE:" + name)
    return ast.literal_eval(found[0].value)


def check_inputs(root=ROOT):
    """Authenticate fixed source bytes and explicit physical interpretation."""
    lock_path = relative_file(root, PACKET / "inputs.lock.json")
    if sha256(lock_path) != LOCK_SHA256:
        raise ValueError("REVIEWED_INPUT_LOCK_CHANGED")
    lock = read_json(lock_path)
    checked = []
    for path, expected in lock["files"].items():
        actual = sha256(relative_file(root, path))
        if actual != expected:
            raise ValueError("INPUT_HASH_MISMATCH:" + path)
        checked.append({"path": path, "sha256": actual})
    cards = {name: read_json(root / PACKET / (name + ".json")) for name in
             ("source_card", "theory_card", "frozen_reference", "semantic_review")}
    if (cards["semantic_review"].get("verdict") != "CONDITIONAL_PROXY_MODEL_ACCEPTABLE"
            or cards["semantic_review"].get("physical_approved") is not False):
        raise ValueError("SOURCE_SEMANTIC_REVIEW_SCOPE_MISMATCH")
    spec_hash = sha256(root / FORMAL / "Specification.lean")
    if (cards["theory_card"]["lean_binding"]["specification"] != str(FORMAL / "Specification.lean")
            or cards["theory_card"]["lean_binding"]["specification_sha256"] != spec_hash):
        raise ValueError("THEORY_SPECIFICATION_BINDING_MISMATCH")
    sources = {}
    for source in cards["source_card"]["sources"]:
        path = relative_file(root, source["path"])
        if sha256(path) != source["sha256"]:
            raise ValueError("SOURCE_BYTES_CHANGED:" + source["source_id"])
        sources[source["source_id"]] = path
    base = read_json(sources["baseline_contract"])
    plan = read_json(sources["r1_flow_plan"])
    previous = read_json(sources["r1_kinematics"])
    q = base["quantities"]
    state = plan["selected_study_property_state"]
    checks = {
        "target": base["model_id"] == plan["target"] == "522-35.4179",
        "D_reference": q["D"]["value"] == plan["nominal_diameter_m"] == .2,
        "parent_axial_pose": q["lift"]["value"] == plan["pose"]["disc_lift_mm"] == 57.,
        "Q_research_target": q["Q_target"]["value"] == _literal_assignment(sources["research_flow_definition"], "Q_M3H"),
        "K_research_limit": q["K_limit"]["value"] == _literal_assignment(sources["research_flow_definition"], "TOL")["target_kz"],
        "rho": q["rho"]["value"] == state["density_kg_m3"],
        "nu": q["nu"]["value"] == state["kinematic_viscosity_m2_s"],
        "mu": q["mu"]["value"] == state["dynamic_viscosity_Pa_s"],
        "T": q["T"]["value"] == state["temperature_C"],
        "S": q["S"]["value"] == state["salinity_g_kg"],
        "p_abs": q["p_abs"]["value"] == state["pressure_MPa_absolute"],
        "not_measured": state["actual_duty_or_measurement"] is False,
        "paused_policy": _literal_assignment(sources["paused_policy"], "OPERATOR_PAUSED") is True,
        "no_observations": base["observations"] is None,
        "existing_50mm_result": previous["kinematics"]["lift_for_equal_ideal_areas_mm"] == 50.,
        "existing_result_is_research": previous["status"] == "NORMALIZED_STUDY_ONLY",
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise ValueError("SOURCE_PROJECTION_MISMATCH:" + ",".join(failed))
    return base, cards, {"status": "REVIEWED_BYTES_AND_PROJECTIONS_MATCH",
                         "checked_inputs": checked, "projection_checks": checks,
                         "raw_property_revalidation": "PRIOR_PHASE_ONLY",
                         "standards_archive_completeness": "NOT_A_TASK_DEPENDENCY"}


def check_pose_records(root, base, inputs):
    """Link archived *records* to the parent only. No STEP or private inputs needed."""
    from data_revalidation import LOCK, LOCK_SHA256, capture, load_lock, parse_json

    lock_path = LOCK.relative_to(ROOT)
    lock = load_lock(root / lock_path.parent)
    files, receipt = capture(root, lock["repository_files"])
    bad = [r["path"] for r in receipt["files"] if r["status"] != "VERIFIED"]
    if bad:
        raise ValueError("POSE_RECORD_MISSING_OR_CHANGED:" + ",".join(bad))
    pose = parse_json(files["framework/cad/p08-pose/pose_chain.json"])
    fdg = parse_json(files["framework/cad/p08-pose/FDG1_验证摘要.json"])
    review = fdg["independent_export_review"]
    manifest = {"source/" + item["file"]: item["sha256"] for item in fdg["source_manifest"]["sources"]}
    hashes = review["tested_hashes"]
    lift = base["quantities"]["lift"]
    moves = review["pose_identity"]
    checks = {
        "locked_contract": base == parse_json(files[lock["paths"]["study_contract"]])
                           and all(base[k] == lock[k] for k in ("model_id", "study_id", "domain", "geometry_revision")),
        "archived_parent_only": base["geometry_revision"] == hashes["output/AGR1_open_seal_omitted_proxy_main_mm.step"]
                                and pose["historical_tested_hashes"] == hashes,
        "historical_input_identities": all(hashes.get(k, manifest.get(k)) == v
                                           for k, v in lock["geometry_sources"].items())
                                       and all(lock["geometry_sources"][k] == v for k, v in manifest.items()),
        "nominal_pose": pose["nominal_pose"] == fdg["geometry_results"]["inputs"]["pose"]
                        and lift["unit"] == "mm" and lift["value"] == pose["nominal_pose"]["disc_lift_mm"],
        "four_nominal_translations": moves == pose["historical_pose_identity"]
                                     and set(moves) == {"disc_AGR1", "stem_source", "shoe_source", "retainer_source"}
                                     and all(m["source_translation_z_mm"] == lift["value"] for m in moves.values()),
        "seat_datum_unverified": pose["actual_product_seat_datum_verified"] is False,
        "historical_holds_preserved": pose["historical_qualification_holds"] == review["qualification_holds"]
                                       and pose["final_mesh_mapping_verified"] is False,
    }
    failed = [key for key, passed in checks.items() if not passed]
    if failed:
        raise ValueError("POSE_CONTEXT_MISMATCH:" + ",".join(failed))
    inputs["projection_checks"].update(checks)
    inputs["checked_inputs"].extend({"path": name, "sha256": value}
                                    for name, value in {str(lock_path): LOCK_SHA256, **lock["repository_files"]}.items())


def expression_dimension(expression, variables):
    """Evaluate L/M/T exponents, never eval a physical or numeric expression."""
    zero = (Fraction(0),) * 3

    def walk(node):
        if isinstance(node, ast.Name) and node.id in variables:
            return tuple(map(Fraction, variables[node.id]))
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if not math.isfinite(node.value):
                raise ValueError("NONFINITE_EXPRESSION_CONSTANT")
            return zero
        if isinstance(node, ast.BinOp):
            a = walk(node.left)
            if isinstance(node.op, ast.Pow):
                if not isinstance(node.right, ast.Constant) or type(node.right.value) is not int:
                    raise ValueError("INTEGER_DIMENSION_EXPONENT_REQUIRED")
                return tuple(v * node.right.value for v in a)
            b = walk(node.right)
            if isinstance(node.op, ast.Mult):
                return tuple(x + y for x, y in zip(a, b))
            if isinstance(node.op, ast.Div):
                return tuple(x - y for x, y in zip(a, b))
            if isinstance(node.op, (ast.Add, ast.Sub)) and a == b:
                return a
        raise ValueError("INVALID_DIMENSION_EXPRESSION")

    return walk(ast.parse(expression, mode="eval").body)


def check_dimensions(card):
    if card["dimension_basis"] != ["length", "mass", "time"]:
        raise ValueError("DIMENSION_BASIS_MISMATCH")
    variables = {name: row["dimension"] for name, row in card["quantities"].items()}
    variables["pi"] = [0, 0, 0]
    checked = []
    for relation in card["relations"]:
        actual = expression_dimension(relation["expression"], variables)
        expected = tuple(map(Fraction, relation["dimension"]))
        if actual != expected:
            raise ValueError("DIMENSION_MISMATCH:" + relation["id"])
        variables[relation["id"]] = actual
        checked.append({"relation": relation["id"], "dimension": list(map(int, actual))})
    return {"status": "EXECUTABLE_DIMENSION_CHECK_PASSED", "basis": card["dimension_basis"],
            "relations": checked, "lean_proved": False,
            "scope": "Dimensions only; semantic roles and numerical unit conversion are separate checks."}


def check_receipt(root, receipt, log_path):
    """Reject stale/fabricated structure; called only after this process compiles.

    This is not a digital signature or a hostile-host attestation. Fresh verifier
    invocation, reviewed sources, and the trusted local toolchain are required.
    """
    if receipt.get("status") != "VERIFIED" or receipt.get("errors"):
        raise ValueError("LEAN_VERIFICATION_FAILED")
    if receipt.get("scope") != "conditional_mathematics_only":
        raise ValueError("LEAN_SCOPE_MISMATCH")
    files = receipt.get("source_sha256", {})
    required = {"Specification.lean", "Proofs.lean", "AxiomAudit.lean", "verify.py",
                "lean-toolchain", "lakefile.lean", "lake-manifest.json", "toolchain-provenance.json"}
    if set(files) != required:
        raise ValueError("LEAN_SOURCE_BINDINGS_INCOMPLETE")
    for name, expected in files.items():
        if sha256(relative_file(root, FORMAL / name)) != expected:
            raise ValueError("STALE_PROOF_SOURCE:" + name)
    if receipt.get("frozen_specification_sha256") != files["Specification.lean"]:
        raise ValueError("LEAN_FROZEN_SPECIFICATION_MISMATCH")
    manifest = read_json(root / FORMAL / "lake-manifest.json")
    expected_deps = {p["name"]: (p["url"], p["rev"]) for p in manifest["packages"]}
    deps = receipt.get("dependencies")
    if (not isinstance(deps, list) or len(deps) != len(expected_deps)
            or {p.get("name") for p in deps} != set(expected_deps)):
        raise ValueError("LEAN_DEPENDENCY_BINDINGS_INCOMPLETE")
    for package in deps:
        if ((package.get("url"), package.get("commit")) != expected_deps[package["name"]]
                or package.get("tracked_sources_clean") is not True):
            raise ValueError("LEAN_DEPENDENCY_IDENTITY_MISMATCH")
    if receipt.get("compiler", {}).get("toolchain") != "leanprover/lean4:v4.12.0":
        raise ValueError("LEAN_TOOLCHAIN_MISMATCH")
    if sha256(log_path) != receipt.get("log", {}).get("sha256"):
        raise ValueError("LEAN_LOG_HASH_MISMATCH")
    commands = receipt.get("commands", [])
    if not commands or any(type(x.get("exit_code")) is not int or x["exit_code"] != 0 for x in commands):
        raise ValueError("LEAN_COMMAND_NOT_SUCCESSFUL")
    required_commands = [["lake", "build", "Specification", "Proofs"],
                         ["lake", "env", "lean", "AxiomAudit.lean"]]
    if any(c not in [x.get("argv") for x in commands] for c in required_commands):
        raise ValueError("LEAN_COMPILE_COMMAND_MISSING")
    rows = receipt.get("theorems", [])
    if len(rows) != len(THEOREMS) or {x.get("name") for x in rows} != THEOREMS:
        raise ValueError("LEAN_THEOREM_SET_MISMATCH")
    for row in rows:
        if (row.get("kernel_checked") is not True or not isinstance(row.get("axioms"), list)
                or not all(isinstance(a, str) for a in row["axioms"])
                or len(row["axioms"]) != len(set(row["axioms"]))
                or not set(row["axioms"]) <= ALLOWED_AXIOMS):
            raise ValueError("LEAN_AXIOM_AUDIT_FAILED")
        if row.get("obligation") != OBLIGATIONS[row["name"]]:
            raise ValueError("LEAN_OBLIGATION_MISMATCH")
    return True


def _expect(record, **fields):
    """Require explicit keys, including nulls. Do not accept 0/1 as booleans."""
    for name, expected in fields.items():
        if name not in record or digest(record[name]) != digest(expected):
            raise ValueError("LIFT_REVIEW_MISMATCH:" + name)


def _review_layers(study, count):
    # The core cannot certify its own proof or evidence. Only the runner can
    # upgrade these rows, after the source and optional compiler checks.
    _expect(study, formal_proof={"status": "NOT_RUN_BY_CORE", "engine": None},
            source_identity_status="CALLER_BYTE_VERIFICATION_REQUIRED")
    _expect(study["T35"], production_dependencies_completed=False)
    layers = study["T35"]["evidence"]
    statuses = {
        "source_identity": "CALLER_BYTE_VERIFICATION_REQUIRED",
        "physical_semantics": "DECLARATIONS_STRUCTURALLY_CHECKED_ASSUMPTIONS_EXPLICIT",
        "conditional_arithmetic": "EVALUATED",
        "concrete_proxy_instances": "CHECKED",
        "Lean_model_theorems": "EXTERNAL_MODEL_CERTIFICATE_REQUIRED",
        "physical_validation": "NOT_VALIDATED",
    }
    by_name = {r["layer"]: r for r in layers}
    if len(layers) != len(statuses) or {k: r["status"] for k, r in by_name.items()} != statuses:
        raise ValueError("EVIDENCE_LAYER_MISMATCH")
    _expect(by_name["conditional_arithmetic"], candidate_count=count)
    _expect(by_name["concrete_proxy_instances"], count=count + 1)
    if sorted(by_name["Lean_model_theorems"]["theorem_ids"]) != sorted(THEOREMS):
        raise ValueError("PROXY_THEOREMS_MISMATCH")


def _review_impact(impact, change):
    # Classify by the independently observed change, including the different
    # vocabulary for invalidated and reusable assets in the v1 receipts.
    flow = {"flow_solution", "pressure_observations", "actual_K", "fluid_forces"}
    common = {"fluid_properties", "nominal_reference_area"}
    if change == "lift":
        invalid = flow | {"posed_CAD", "fluid_domain", "mesh", "contact_and_clearance_results"}
        reuse = common | {"reference_velocity", "reference_Re", "reference_dynamic_pressure"}
        recompute = {"ideal_curtain_area", "ideal_area_ratio"}
    elif change == "Q_target":
        invalid = flow | {"flow_boundary_conditions"}
        reuse = common | {"parent_CAD_geometry", "fluid_domain_geometry", "ideal_curtain_area"}
        recompute = {"reference_velocity", "reference_Re", "reference_dynamic_pressure", "limit_equivalent_dp"}
    else:
        invalid, reuse, recompute = set(), {"archived_parent_inputs_only"}, set()
    _expect(impact, changed_quantities=[change] if change else [],
            geometry_reuse=change != "lift", qualified_mesh_available=False)
    for key, expected in (("invalidate", invalid), ("recompute_reference", recompute),
                          ("reusable_under_unchanged_inputs", reuse)):
        if sorted(impact[key]) != sorted(expected):
            raise ValueError("IMPACT_MISMATCH:" + key)


def _review_decision(study, reference, base, theory):
    """Independently project the locked samples onto the proposed T36/T37 decision."""
    _expect(study, status="CONDITIONALLY_EVALUATED", operator_paused=True,
            theory_sha256=digest(theory), scope=theory["scope"])
    parent, control = study["parent"], study["controls"][0]
    h0 = float(reference["parent_lift_mm"])
    q0 = float(reference["flow_control"]["Q_parent_m3_h"])
    q1 = float(reference["flow_control"]["Q_control_m3_h"])
    samples = {float(r["lift_mm"]): Decimal(r["ratio_decimal"]) for r in reference["samples"]}
    rows = {r["lift_mm"]: r for r in study["candidates"]}
    _review_layers(study, len(samples))
    if digest(rows[h0]) != digest(parent) or len(rows) != len(samples) or len(study["feedback"]) != len(samples):
        raise ValueError("PARENT_OR_FEEDBACK_MISMATCH")
    _expect(parent, lift_mm=h0, flow_m3_h=q0)
    _expect(control, control_type="FLOW_SENSITIVITY", lift_mm=h0, flow_m3_h=q1)
    for row in [study, parent, control, *rows.values()]:
        _expect(row, physical_validated=False, manufacturing_authorized=False, solver_started=False,
                actual_dp_Pa=None, actual_K=None, actual_Q_m3s=None)
        if sorted(row["theorem_ids_required"]) != sorted(THEOREMS) or "formal_model_binding" in row:
            raise ValueError("UNVERIFIED_MODEL_BINDING")

    baseline = contract_audit(base)["normalized_quantities"]
    area = math.pi * float(reference["diameter_m"]) ** 2 / 4
    tolerance = reference["roundoff_comparison"]
    for row in [*rows.values(), control]:
        h, q = row["lift_mm"], q1 if row is control else q0
        moved = h != h0
        change = "lift" if moved else "Q_target" if q != q0 else None
        changed = [change] if change else []
        params = {k: {key: v[key] for key in ("role", "value", "unit")} for k, v in baseline.items()}
        params["lift"]["value"] = h / 1000
        params["Q_target"]["value"] = q / 3600
        fingerprint = digest({"model_id": base["model_id"], "domain": base["domain"],
                              "quantities": params, "source_refs": base["source_refs"],
                              "parent_geometry_revision": base["geometry_revision"], "proxy": theory["proxy"]})
        identity = "lift-proxy-" + fingerprint[:20]
        geometry = base["geometry_revision"]
        _expect(row, candidate_id=identity, parameter_sha256=fingerprint, theory_sha256=digest(theory),
                normalized_parameters=params, flow_m3_h=q, parent_geometry_revision=geometry,
                parent_study_id=base["study_id"], study_id=base["study_id"] + "/" + identity,
                is_parent=not changed, parent_candidate_id=parent["candidate_id"] if change else None,
                geometry_revision=None if moved else geometry, proposed_geometry_revision=None,
                geometry_status="NOT_GENERATED" if moved else "ARCHIVED_PARENT_NOT_REVALIDATED",
                arithmetic_context_geometry_id="UNBUILT_PROPOSAL:" + fingerprint if moved else geometry)
        audit = contract_audit(instance_contract(base, changed, h, q, fingerprint))
        _expect(row, arithmetic_input_sha256=audit["input_contract_sha256"], arithmetic_status=audit["status"],
                flow_reference=audit["reference"], source_holds=audit["holds"],
                formal_proof_status="EXTERNAL_MODEL_CERTIFICATE_REQUIRED")
        _expect(row["admissibility"], status="CONCRETE_PROXY_INSTANCE_ADMISSIBLE",
                checks=dict.fromkeys(("D_positive_finite", "lift_positive_finite", "within_research_envelope",
                                      "nominal_reference_role_checked", "same_diameter_proxy_declared",
                                      "bore_area_nonzero"), True))
        geo = row["geometric_reference"]
        _expect(geo, meets_ideal_area_screen=samples[h] >= 1, ideal_area_ratio_fraction=str(Fraction(samples[h])),
                equal_ideal_area_lift_mm=float(reference["equal_area_lift_mm"]))
        for field, expected in (("bore_area_m2", area), ("ideal_area_ratio", float(samples[h])),
                                ("ideal_curtain_area_m2", area * float(samples[h]))):
            if (type(geo[field]) not in (int, float) or not math.isclose(geo[field], expected,
                    rel_tol=tolerance["relative_tolerance"], abs_tol=tolerance["absolute_tolerance"])):
                raise ValueError("GEOMETRIC_REFERENCE_MISMATCH:" + field)
        _review_impact(row["change_impact"], change)

    for feedback, h in zip(study["feedback"], sorted(samples)):
        _expect(feedback, candidate_id=rows[h]["candidate_id"], lift_mm=h,
                result="MEETS_IDEAL_SCREEN" if samples[h] >= 1 else "BELOW_IDEAL_SCREEN",
                actual_pressure_loss_inferred=False)
    for key in ("T35", "T36", "T37"):
        _expect(study[key], task_id=key, scope="lift_proxy_research", production_task_status="NOT_COMPLETED")
    selected = rows[min(h for h, ratio in samples.items() if ratio >= 1)]
    _expect(study["T36"], selected_candidate_id=selected["candidate_id"], research_decision="ITERATE",
            product_decision="HOLD", optimality_claim=False, retains_parent=False,
            next_action="CHECK_REFERENCE_GEOMETRY_AND_GAP_MAPPING")
    _expect(study["T37"], operator_paused=True, execution_status="PLAN_ONLY")
    request = study["T37"]["change_request"]
    _expect(request, parent_candidate_id=parent["candidate_id"], candidate_id=selected["candidate_id"],
            parameter_patch=[{"quantity": "lift", "unit": "mm", "basis": "research_assumption",
                              "from": h0, "to": selected["lift_mm"]}],
            change_impact=selected["change_impact"], quality_gate_policy="RETAIN_EXISTING_GATES_AND_OPERATOR_PAUSE")
    steps = request["next_round_plan"]
    prerequisites = {"geometry_semantics": [], "candidate_CAD": ["geometry_semantics"],
                     "fluid_domain": ["candidate_CAD"], "mesh_quality": ["fluid_domain"],
                     "pressure_and_flow": ["mesh_quality"], "force_and_structure": ["candidate_CAD", "pressure_and_flow"]}
    if [s["id"] for s in steps] != list(prerequisites):
        raise ValueError("UNVERIFIED_OR_UNPAUSED_PLAN")
    for step in steps:
        deps = prerequisites[step["id"]]
        _expect(step, depends_on=deps, status="NOT_STARTED_PAUSED" if deps else "NEEDED")


def compare_reference(study, reference, *, base=None, theory=None):
    """Compare a separately frozen algebraic expectation to candidate outputs."""
    expected = {Decimal(str(r["lift_mm"])): Decimal(r["ratio_decimal"])
                for r in reference["samples"]}
    records = study["candidates"]
    # Candidate result field mapping is intentionally explicit, not heuristically
    # guessed from arbitrary nested JSON. See lift_research_core's output schema.
    observed = {Decimal(str(r["lift_mm"])): r["geometric_reference"]["ideal_area_ratio"]
                for r in records}
    if set(observed) != set(expected) or len(records) != len(expected):
        raise ValueError("REFERENCE_CANDIDATE_SET_MISMATCH")
    tolerance = reference["roundoff_comparison"]
    for lift, ratio in observed.items():
        if not math.isclose(ratio, float(expected[lift]),
                            rel_tol=tolerance["relative_tolerance"], abs_tol=tolerance["absolute_tolerance"]):
            raise ValueError("INDEPENDENT_REFERENCE_MISMATCH:" + str(lift))
    if len(study["controls"]) != 1:
        raise ValueError("FLOW_CONTROL_COUNT_MISMATCH")
    parent, control = study["parent"], study["controls"][0]
    if (Decimal(str(parent["flow_m3_h"])) != Decimal(reference["flow_control"]["Q_parent_m3_h"])
            or Decimal(str(control["flow_m3_h"])) != Decimal(reference["flow_control"]["Q_control_m3_h"])):
        raise ValueError("FLOW_CONTROL_PARAMETERS_MISMATCH")
    for metric, ref_key in (("reference_velocity_m_s", "velocity_ratio_decimal"),
                            ("reference_Re", "Re_ratio_decimal"),
                            ("reference_dynamic_pressure_Pa", "dynamic_pressure_ratio_decimal")):
        ratio = control["flow_reference"][metric] / parent["flow_reference"][metric]
        if not math.isclose(ratio, float(reference["flow_control"][ref_key]),
                            rel_tol=tolerance["relative_tolerance"], abs_tol=tolerance["absolute_tolerance"]):
            raise ValueError("FLOW_CONTROL_REFERENCE_MISMATCH:" + metric)
    if any(row["flow_reference"] != parent["flow_reference"] for row in records):
        raise ValueError("LIFT_ONLY_MUTATION_CHANGED_REFERENCE_FLOW")
    if base is None or theory is None:
        base, cards, _ = check_inputs()
        theory = cards["theory_card"]
    _review_decision(study, reference, base, theory)
    return {"status": "INDEPENDENT_REFERENCE_MATCH", "sample_count": len(expected),
            "scope": "Ideal ratios, parameter identities, invalidation and paused research decision only."}


def run_study(output, verify_proof=False, root=ROOT, *, review_pose=False):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {"schema": "valve.formalgen_lift_run/v1", "version": "1.1.0",
              "executed_at_utc": datetime.now(timezone.utc).isoformat(),
              "status": "BLOCKED", "errors": [], "solver_started": False,
              "physical_validated": False, "manufacturing_authorized": False,
              "formal_proof": {"status": "NOT_RUN"}}
    artifact_names = ("evidence_matrix.json", "decision.json", "next_round_plan.json", "mutation_feedback.json")
    # This directory belongs to this runner. Replace all prior derived verdicts
    # before doing work, so an interrupted/failed rerun cannot leave a current
    #-looking old successful decision. Source/model/proof files are never outputs.
    for name in ("run.json", "lean.receipt.json", "lean.receipt.log") + artifact_names:
        if (output / name).is_symlink():
            raise ValueError("OUTPUT_SYMLINK_FORBIDDEN:" + name)
    pending = {"schema": "valve.scoped_research_artifact/v1", "version": "1.1.0",
               "status": "NOT_RUN_THIS_INVOCATION", "executed_at_utc": report["executed_at_utc"]}
    for name in artifact_names + ("lean.receipt.json", "run.json"):
        (output / name).write_text(json.dumps(pending, indent=2) + "\n")
    (output / "lean.receipt.log").write_text("")
    try:
        base, cards, inputs = check_inputs(root)
        if review_pose:
            check_pose_records(root, base, inputs)
        report["input_validation"] = inputs
        report["semantic_review"] = cards["semantic_review"]
        report["dimensional_review"] = check_dimensions(cards["theory_card"])
        model_binding = {name: sha256(root / PACKET / (name + ".json")) for name in cards}
        model_binding["specification"] = sha256(root / FORMAL / "Specification.lean")
        report["model_bindings_sha256"] = model_binding
        report["model_sha256"] = digest(model_binding)
        modules = ["formalgen_lift.py", "lift_research_core.py", "research_formula_contract.py"]
        if review_pose:
            modules.append("data_revalidation.py")
        report["implementation_sha256"] = {name: sha256(root / "framework/tools" / name) for name in modules}
        # Keep the reviewer's source records independent of generator-side edits.
        study = evaluate_lift_study(deepcopy(base), deepcopy(cards["theory_card"]))
        if study.get("errors"):
            raise ValueError("CANDIDATE_RESEARCH_BLOCKED:" + ",".join(study["errors"]))
        report["reference_review"] = compare_reference(study, cards["frozen_reference"],
                                                       base=base, theory=cards["theory_card"])
        report["study"] = study
        for layer in study["T35"]["evidence"]:
            if layer["layer"] == "source_identity":
                layer.update(status=inputs["status"],
                             provenance_scope="Committed study plan and research records; upstream raw property replay remains the prior phase.")
            elif layer["layer"] == "physical_semantics":
                layer.update(status="INDEPENDENT_REVIEW_BOUND", review_sha256=model_binding["semantic_review"])
        report["status"] = "CONDITIONAL_ARITHMETIC_READY"
        if verify_proof:
            receipt_path = output / "lean.receipt.json"
            log_path = output / "lean.receipt.log"
            argv = [sys.executable, str(root / FORMAL / "verify.py"), "--output", str(receipt_path), "--log", str(log_path)]
            proc = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=600, check=False)
            report["verifier_process_exit_code"] = proc.returncode
            if proc.returncode != 0:
                raise ValueError("FRESH_LEAN_VERIFIER_FAILED:" + proc.stdout.strip()[-1200:])
            receipt = read_json(receipt_path)
            check_receipt(root, receipt, log_path)
            # Recheck source/model inputs after proof execution, before attaching.
            refreshed, _, fresh_inputs = check_inputs(root)
            if review_pose:
                check_pose_records(root, refreshed, fresh_inputs)
            for name, expected in report["implementation_sha256"].items():
                if sha256(root / "framework/tools" / name) != expected:
                    raise ValueError("IMPLEMENTATION_CHANGED_DURING_RUN:" + name)
            report["formal_proof"] = {
                "status": "FRESH_KERNEL_VERIFIED", "scope": "conditional_mathematics_only",
                "receipt_sha256": sha256(receipt_path), "receipt": receipt_path.name,
                "log_sha256": sha256(log_path), "theorem_count": len(receipt["theorems"]),
                "model_sha256": report["model_sha256"],
                "proof_sources_sha256": receipt["source_sha256"],
                "compiler": receipt["compiler"],
            }
            report["status"] = "FORMAL_PROXY_RESEARCH_VERIFIED"
            for layer in study["T35"]["evidence"]:
                if layer["layer"] == "Lean_model_theorems":
                    layer.update(status="FRESH_KERNEL_VERIFIED", receipt_sha256=sha256(receipt_path))
            study["formal_proof"] = dict(report["formal_proof"])
            for candidate in [study["parent"]] + study["candidates"] + study["controls"]:
                candidate["formal_model_binding"] = {"model_sha256": report["model_sha256"],
                    "receipt_sha256": sha256(receipt_path), "scope": "Conditional shared model; each instance retains its own admissibility and parameter hash."}
                candidate["formal_proof_status"] = "SHARED_MODEL_KERNEL_VERIFIED_INSTANCE_CHECKED"
        report["task_readiness"] = {"formula_research": True, "physical_optimization": False,
            "geometry_execution": "PAUSED", "CFD_execution": "PAUSED",
            "missing_standards_archive_assets": "Not used by this mathematical task; still unresolved in the archive."}
    except (ValueError, KeyError, TypeError, ArithmeticError, OSError, subprocess.SubprocessError) as exc:
        report.pop("study", None)
        report["status"] = "BLOCKED"
        report["errors"].append(f"{type(exc).__name__}: {exc}")
    if report["status"] != "BLOCKED":
        for key, filename in (("T35", "evidence_matrix.json"), ("T36", "decision.json"),
                              ("T37", "next_round_plan.json"), ("feedback", "mutation_feedback.json")):
            value = {"schema": "valve.scoped_research_artifact/v1", "version": "1.1.0",
                     "status": report["status"], "executed_at_utc": report["executed_at_utc"],
                     "model_sha256": report["model_sha256"], "result": report["study"][key]}
            (output / filename).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    else:
        for name in artifact_names:
            (output / name).write_text(json.dumps({**pending, "status": "BLOCKED", "errors": report["errors"]}, indent=2) + "\n")
    (output / "run.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new evidence directory; sources are read-only.")
    parser.add_argument("--verify-proof", action="store_true", help="Actually compile with pinned Lean/Lake on PATH.")
    parser.add_argument("--review-pose", action="store_true",
                        help="Cross-check the frozen nominal parent records. Does not load or build geometry.")
    args = parser.parse_args()
    report = run_study(args.output, args.verify_proof, review_pose=args.review_pose)
    print(json.dumps({"status": report["status"], "formal_proof": report["formal_proof"]["status"],
                      "errors": report["errors"], "solver_started": False}, ensure_ascii=False))
    return 2 if report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    sys.exit(main())
