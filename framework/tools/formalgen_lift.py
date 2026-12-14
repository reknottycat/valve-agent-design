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
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from lift_research_core import evaluate_lift_study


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


def compare_reference(study, reference):
    """Compare a separately frozen algebraic expectation to candidate outputs."""
    expected = {Decimal(str(r["lift_mm"])): Decimal(r["ratio_decimal"])
                for r in reference["samples"]}
    records = study["candidates"]
    # Candidate result field mapping is intentionally explicit, not heuristically
    # guessed from arbitrary nested JSON. See lift_research_core's output schema.
    observed = {Decimal(str(r["lift_mm"])): r["geometric_reference"]["ideal_area_ratio"]
                for r in records}
    if set(observed) != set(expected):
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
    return {"status": "INDEPENDENT_REFERENCE_MATCH", "sample_count": len(expected),
            "scope": "Same-diameter ideal area ratios; not pressure predictions."}


def run_study(output, verify_proof=False, root=ROOT):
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
        report["input_validation"] = inputs
        report["semantic_review"] = cards["semantic_review"]
        report["dimensional_review"] = check_dimensions(cards["theory_card"])
        model_binding = {name: sha256(root / PACKET / (name + ".json")) for name in cards}
        model_binding["specification"] = sha256(root / FORMAL / "Specification.lean")
        report["model_bindings_sha256"] = model_binding
        report["model_sha256"] = digest(model_binding)
        report["implementation_sha256"] = {name: sha256(root / "framework/tools" / name)
                                            for name in ("formalgen_lift.py", "lift_research_core.py", "research_formula_contract.py")}
        study = evaluate_lift_study(base, cards["theory_card"])
        report["study"] = study
        if study.get("errors"):
            raise ValueError("CANDIDATE_RESEARCH_BLOCKED:" + ",".join(study["errors"]))
        report["reference_review"] = compare_reference(study, cards["frozen_reference"])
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
            check_inputs(root)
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
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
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
    args = parser.parse_args()
    report = run_study(args.output, args.verify_proof)
    print(json.dumps({"status": report["status"], "formal_proof": report["formal_proof"]["status"],
                      "errors": report["errors"], "solver_started": False}, ensure_ascii=False))
    return 2 if report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    sys.exit(main())
