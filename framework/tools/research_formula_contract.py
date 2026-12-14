"""Typed, conditional arithmetic for the held-open DN200 research study.

This module does not run Lean, CFD, CAD, or read private standards. ``source_evidence``
is supplied by the caller's trusted file-reading/review layer: a JSON record cannot
prove that its own SHA256 was calculated from real bytes. Identity, source meaning,
arithmetic, formal proof, and physical validation remain separate in every result.

Candidate schema ``valve.research_formula/v1``:
  model_id, geometry_revision, study_id, domain, source_refs: {id: sha256},
  quantities: {name: {value, unit, role, basis, source_id, reason?}},
  observations: null or the observation record described by ``_observations``.

Source evidence is indexed by source_id. Each record supplies identity_status
BYTES_VERIFIED, sha256, semantic_status SOURCE_FIELDS_REVIEWED, the same three
context fields and domain, and quantities in the same value/unit/role format.
An explicit research_assumption needs a reason; it never becomes a sourced fact.
No caller-supplied proof or validation flag can grant a formal/physical certificate.
"""

from copy import deepcopy
import hashlib
import json
import math
import re


SCHEMA = "valve.research_formula/v1"
REPORT_SCHEMA = "valve.research_formula_audit/v1"
CONTEXT = ("model_id", "geometry_revision", "study_id")
DOMAIN = {
    "medium": "seawater",
    "flow_model": "constant_density_incompressible",
    "pose_mode": "fixed_held_open",
    "reference_area": "nominal_circle",
    "pressure_definition": "area_mean_static_port_to_port_including_extensions",
}
# unit -> (multiplier, offset) to the reported canonical unit. No expression eval.
LENGTH = {"m": (1., 0.), "mm": (.001, 0.), "cm": (.01, 0.)}
FLOW = {"m3/s": (1., 0.), "m3/h": (1./3600., 0.), "L/s": (.001, 0.),
        "L/min": (1./60000., 0.), "m³/s": (1., 0.), "m³/h": (1./3600., 0.)}
PRESSURE = {"Pa": (1., 0.), "kPa": (1000., 0.), "MPa": (1e6, 0.)}
KINEMATIC_PRESSURE = {"m2/s2": (1., 0.), "m²/s²": (1., 0.), "cm2/s2": (1e-4, 0.)}
SPECS = {
    "D": ("nominal_diameter", "m", LENGTH),
    "Q_target": ("target_volumetric_flow", "m3/s", FLOW),
    "lift": ("imposed_axial_lift", "m", LENGTH),
    "rho": ("density", "kg/m3", {"kg/m3": (1., 0.), "g/cm3": (1000., 0.), "kg/L": (1000., 0.)}),
    "nu": ("kinematic_viscosity", "m2/s", {"m2/s": (1., 0.), "mm2/s": (1e-6, 0.), "cSt": (1e-6, 0.)}),
    "mu": ("dynamic_viscosity", "Pa*s", {"Pa*s": (1., 0.), "mPa*s": (.001, 0.)}),
    "T": ("fluid_temperature", "degC", {"degC": (1., 0.), "°C": (1., 0.), "K": (1., -273.15)}),
    "S": ("mass_salinity", "g/kg", {"g/kg": (1., 0.), "kg/kg": (1000., 0.)}),
    "p_abs": ("property_reference_absolute_pressure", "Pa", PRESSURE),
    "K_limit": ("research_loss_coefficient_limit", "1", {"1": (1., 0.)}),
}
OBS_SPECS = {
    "p_in": ("inlet_area_mean_static_kinematic_pressure", "m2/s2", KINEMATIC_PRESSURE),
    "p_out": ("outlet_area_mean_static_kinematic_pressure", "m2/s2", KINEMATIC_PRESSURE),
    "Q_in": ("inlet_outward_volumetric_flux", "m3/s", FLOW),
    "Q_out": ("outlet_outward_volumetric_flux", "m3/s", FLOW),
}
BASELINE = {"D": .2, "Q_target": 100./3600., "lift": .057,
            "rho": 1024.9109328963, "nu": 1.0504609627009073e-6,
            "mu": .0010766289252529323, "T": 20., "S": 35.,
            "p_abs": 101325., "K_limit": 6.}
FORMULAS = {
    "reference_area_m2": "pi * D_m**2 / 4 (nominal circle; not measured mesh area)",
    "reference_velocity_m_s": "Q_target_m3_s / reference_area_m2",
    "reference_dynamic_pressure_Pa": "rho_kg_m3 * reference_velocity_m_s**2 / 2",
    "reference_Re": "reference_velocity_m_s * D_m / nu_m2_s",
    "limit_equivalent_dp_Pa": "K_limit * reference_dynamic_pressure_Pa (not an observation)",
    "actual_dp_Pa": "rho_kg_m3 * (p_in_kinematic - p_out_kinematic)",
    "actual_K": "actual_dp_Pa / (rho_kg_m3 * (Q_out_m3_s / reference_area_m2)**2 / 2)",
}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def _quantity(raw, spec, label):
    if not isinstance(raw, dict):
        raise ValueError("QUANTITY_RECORD_REQUIRED:" + label)
    role, unit, scales = spec
    if raw.get("role") != role:
        raise ValueError("QUANTITY_ROLE_MISMATCH:" + label)
    if not isinstance(raw.get("unit"), str) or raw["unit"] not in scales:
        raise ValueError("QUANTITY_UNIT_MISMATCH:" + label)
    value = raw.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("FINITE_REAL_REQUIRED:" + label)
    try:
        value = float(value)
        scale, offset = scales[raw["unit"]]
        value = value * scale + offset
    except (ValueError, OverflowError):
        raise ValueError("FINITE_REAL_REQUIRED:" + label) from None
    if not math.isfinite(value):
        raise ValueError("FINITE_REAL_REQUIRED:" + label)
    return {"value": value, "unit": unit, "role": role}


def _same_value(a, b):
    # Unit conversion rounding only, not an engineering acceptance tolerance.
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-14)


def _source(source_id, candidate, evidence, report):
    if not _text(source_id):
        report["errors"].append("SOURCE_ID_REQUIRED")
        return None
    pin = candidate.get("source_refs", {}).get(source_id)
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{64}", pin):
        report["holds"].append("SOURCE_PIN_MISSING:" + source_id)
    row = evidence.get(source_id)
    if not isinstance(row, dict):
        report["holds"].append("SOURCE_NOT_LOADED:" + source_id)
        return None
    if row.get("identity_status") != "BYTES_VERIFIED":
        report["holds"].append("SOURCE_BYTES_NOT_VERIFIED:" + source_id)
    actual_hash = row.get("sha256")
    if not isinstance(actual_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", actual_hash):
        report["holds"].append("SOURCE_ACTUAL_HASH_MISSING:" + source_id)
    elif pin and actual_hash != pin:
        report["errors"].append("SOURCE_HASH_MISMATCH:" + source_id)
    if row.get("semantic_status") != "SOURCE_FIELDS_REVIEWED":
        report["holds"].append("SOURCE_SEMANTICS_NOT_REVIEWED:" + source_id)
    for key in CONTEXT:
        if not _text(row.get(key)):
            report["holds"].append("SOURCE_CONTEXT_MISSING:" + source_id + ":" + key)
        elif row[key] != candidate.get(key):
            report["errors"].append("SOURCE_CONTEXT_MISMATCH:" + source_id + ":" + key)
    if row.get("domain") is None:
        report["holds"].append("SOURCE_DOMAIN_NOT_REVIEWED:" + source_id)
    elif row["domain"] != candidate["domain"]:
        report["errors"].append("SOURCE_DOMAIN_MISMATCH:" + source_id)
    return row


def _observations(candidate, evidence, values, report):
    """Read one source-reviewed window; outlet flux is the declared actual Q.

The observation record carries source_id, the three context fields,
input_contract_sha256, window_id, pressure_reference_id, pressure_definition,
flow_reference='outlet', and quantities p_in/p_out/Q_in/Q_out. Its trusted source
record must supply observation_metadata with the same fields and source-reviewed
quantities, plus numerical_quality_status='ACCEPTED_FOR_DERIVATION'. That status
is a caller gate receipt, never a new physical or formal certificate here.
"""
    obs = candidate.get("observations")
    if obs is None:
        return
    if not isinstance(obs, dict):
        report["errors"].append("OBSERVATION_RECORD_REQUIRED")
        return
    if report["errors"] or report["holds"]:
        report["holds"].append("OBSERVATION_INPUTS_NOT_QUALIFIED")
        return
    metadata = list(CONTEXT) + ["input_contract_sha256", "window_id", "pressure_reference_id",
                               "pressure_definition", "flow_reference"]
    for key in metadata:
        if not _text(obs.get(key)):
            report["errors"].append("OBSERVATION_METADATA_REQUIRED:" + key)
    for key in CONTEXT:
        if obs.get(key) != candidate[key]:
            report["errors"].append("OBSERVATION_CONTEXT_MISMATCH:" + key)
    if obs.get("input_contract_sha256") != report["input_contract_sha256"]:
        report["errors"].append("OBSERVATION_INPUT_VERSION_MISMATCH")
    if obs.get("pressure_definition") != DOMAIN["pressure_definition"]:
        report["errors"].append("OBSERVATION_PRESSURE_DEFINITION_MISMATCH")
    if obs.get("flow_reference") != "outlet":
        report["errors"].append("OBSERVATION_ACTUAL_FLOW_REFERENCE_REQUIRED")
    source = _source(obs.get("source_id"), candidate, evidence, report)
    if source is None:
        return
    if source.get("numerical_quality_status") != "ACCEPTED_FOR_DERIVATION":
        report["holds"].append("OBSERVATION_NUMERICAL_QUALITY_NOT_ACCEPTED")
    source_meta = source.get("observation_metadata")
    if not isinstance(source_meta, dict):
        report["holds"].append("OBSERVATION_METADATA_NOT_REVIEWED")
        return
    for key in metadata:
        if source_meta.get(key) != obs.get(key):
            report["errors"].append("OBSERVATION_SOURCE_METADATA_MISMATCH:" + key)
    raw_values, source_values = obs.get("quantities"), source.get("quantities")
    if not isinstance(raw_values, dict) or set(raw_values) != set(OBS_SPECS):
        report["errors"].append("OBSERVATION_QUANTITIES_REQUIRED")
        return
    if not isinstance(source_values, dict):
        report["holds"].append("OBSERVATION_SOURCE_QUANTITIES_NOT_REVIEWED")
        return
    normalized = {}
    for name, spec in OBS_SPECS.items():
        try:
            actual = _quantity(raw_values[name], spec, name)
            reviewed = _quantity(source_values.get(name), spec, "source:" + name)
            if not _same_value(actual["value"], reviewed["value"]):
                report["errors"].append("OBSERVATION_SOURCE_VALUE_MISMATCH:" + name)
            for key in ("window_id", "pressure_reference_id"):
                if key in raw_values[name] and raw_values[name][key] != obs[key]:
                    report["errors"].append("OBSERVATION_MIXED_METADATA:" + name + ":" + key)
            normalized[name] = actual["value"]
        except ValueError as exc:
            report["errors"].append(str(exc))
    if report["errors"] or report["holds"]:
        return
    qi, qo = normalized["Q_in"], normalized["Q_out"]
    if not qi < 0 < qo:
        report["errors"].append("OBSERVATION_FORWARD_OUTWARD_FLUX_SIGNS_REQUIRED")
        return
    try:
        velocity = qo / report["reference"]["reference_area_m2"]
        dynamic = values["rho"] * velocity**2 / 2
        dp = values["rho"] * (normalized["p_in"] - normalized["p_out"])
        coefficient = dp / dynamic
        imbalance = abs(qi + qo) / max(abs(qi), abs(qo))
    except (ZeroDivisionError, OverflowError):
        report["errors"].append("OBSERVATION_NUMERIC_RANGE_UNSUPPORTED")
        return
    if not all(math.isfinite(x) for x in (velocity, dynamic, dp, coefficient, imbalance)) or dynamic <= 0:
        report["errors"].append("OBSERVATION_NUMERIC_RANGE_UNSUPPORTED")
        return
    if dp <= 0:
        report["errors"].append("OBSERVATION_FORWARD_PRESSURE_DROP_REQUIRED")
        return
    report.update(actual_dp_Pa=dp, actual_K=coefficient, actual_Q_m3s=qo,
                  observation_status="SOURCE_BOUND_NUMERIC_DERIVATION_ONLY",
                  observation_imbalance=imbalance,
                  actual_reference_velocity_m_s=velocity)


def contract_audit(candidate, source_evidence=None):
    """Return an audit without changing inputs, files, solver gates, or evidence.

Missing evidence permits explicitly conditional arithmetic. Contradictory source,
role, context, or unit records block the contract. ``SOURCE_BOUND_ARITHMETIC``
requires every value to match its reviewed source. Explicit assumptions instead
produce ``SOURCE_CONTEXT_BOUND_CONDITIONAL_ARITHMETIC``. Neither is proof,
product certification, or permission to run a solver. The caller must
independently obtain source_evidence from bytes.
"""
    report = {
        "schema": REPORT_SCHEMA, "status": "BLOCKED", "contract_valid": False,
        "source_identity_status": "NOT_VERIFIED", "semantic_status": "NOT_REVIEWED",
        "reference": None, "actual_dp_Pa": None, "actual_K": None, "actual_Q_m3s": None,
        "observation_status": "NOT_AVAILABLE", "formal_proof": {"status": "NOT_RUN", "engine": None},
        "physical_validated": False, "manufacturing_authorized": False, "solver_started": False,
        "input_contract_sha256": None, "errors": [], "holds": [], "research_assumptions": [],
        "declared_research_assumptions": [],
        "formulas": dict(FORMULAS),
        "mathematical_domain": {
            "positive_finite": ["D", "Q_target", "lift", "rho", "nu", "mu", "p_abs", "K_limit"],
            "temperature": "T_degC > -273.15; this does not establish the liquid phase",
            "salinity": "0 <= S_g_kg < 1000; correlation applicability is not established",
            "viscosity_relation": "mu = rho * nu checked at relative tolerance 1e-6",
            "observations": "Q_in < 0 < Q_out; common pressure datum and window; positive finite derived pressure drop",
        },
        "limitations": [
            "Source evidence records rely on the caller's independent byte hashing and source review; records do not authenticate themselves.",
            "Equal dimensions do not establish equal physical meaning; only the declared quantity roles are accepted.",
            "Liquid phase, property correlation validity, geometry, mesh, convergence, and experiments are not validated by this arithmetic.",
            "The pressure-loss convention includes straight extensions and does not establish drawing-note compliance or Kv.",
            "Parameter changes do not rebuild geometry or establish natural valve opening.",
        ],
    }
    if not isinstance(candidate, dict):
        report["errors"].append("CANDIDATE_RECORD_REQUIRED")
        return report
    if source_evidence is None:
        source_evidence = {}
    if not isinstance(source_evidence, dict):
        report["errors"].append("SOURCE_EVIDENCE_MAPPING_REQUIRED")
        return report
    if candidate.get("schema") != SCHEMA:
        report["errors"].append("UNSUPPORTED_SCHEMA")
    for key in CONTEXT:
        if not _text(candidate.get(key)):
            report["errors"].append("CONTEXT_REQUIRED:" + key)
    if candidate.get("model_id") != "522-35.4179":
        report["errors"].append("UNSUPPORTED_MODEL")
    if candidate.get("domain") != DOMAIN:
        report["errors"].append("UNSUPPORTED_OR_INCOMPLETE_DOMAIN")
    source_refs = candidate.get("source_refs", {})
    if not isinstance(source_refs, dict):
        report["errors"].append("SOURCE_REFS_MAPPING_REQUIRED")
    raw = candidate.get("quantities")
    if not isinstance(raw, dict) or set(raw) != set(SPECS):
        report["errors"].append("EXPECTED_QUANTITIES:" + ",".join(SPECS))
    if report["errors"]:
        return report
    report["context"] = {key: candidate[key] for key in CONTEXT}
    report["domain"] = deepcopy(candidate["domain"])
    normalized = {}
    for name, spec in SPECS.items():
        try:
            quantity = _quantity(raw[name], spec, name)
            basis = raw[name].get("basis")
            if basis not in ("source", "research_assumption"):
                raise ValueError("QUANTITY_BASIS_REQUIRED:" + name)
            if not _text(raw[name].get("source_id")):
                raise ValueError("QUANTITY_SOURCE_ID_REQUIRED:" + name)
            if basis == "research_assumption":
                if not _text(raw[name].get("reason")):
                    raise ValueError("ASSUMPTION_REASON_REQUIRED:" + name)
                report["research_assumptions"].append(name)
            quantity.update(basis=basis, source_id=raw[name]["source_id"])
            if basis == "research_assumption":
                quantity["reason"] = raw[name]["reason"]
            normalized[name] = quantity
        except ValueError as exc:
            report["errors"].append(str(exc))
    if report["errors"]:
        return report
    values = {key: row["value"] for key, row in normalized.items()}
    for name, value in values.items():
        valid = value > -273.15 if name == "T" else 0 <= value < 1000 if name == "S" else value > 0
        if not valid:
            report["errors"].append("OUTSIDE_MATHEMATICAL_DOMAIN:" + name)
    if not math.isclose(values["rho"] * values["nu"], values["mu"], rel_tol=1e-6, abs_tol=0):
        report["errors"].append("INCONSISTENT_MU_RHO_NU")
    if report["errors"]:
        return report
    used_sources = sorted({row["source_id"] for row in normalized.values()})
    report["input_contract_sha256"] = _digest({
        "schema": SCHEMA, **{key: candidate[key] for key in CONTEXT},
        "domain": candidate["domain"], "quantities": normalized,
        "source_refs": {key: source_refs.get(key) for key in used_sources},
    })
    report["normalized_quantities"] = deepcopy(normalized)
    report["declared_research_assumptions"] = sorted(
        name for name, row in normalized.items() if row["basis"] == "research_assumption")
    changed = [name for name in values if not _same_value(values[name], BASELINE[name])]
    report["changed_from_baseline"] = changed
    report["parameter_status"] = "research_assumption" if changed else "baseline_research_assumptions"
    report["research_assumptions"] = sorted(set(report["research_assumptions"] + changed))
    for source_id in used_sources:
        source = _source(source_id, candidate, source_evidence, report)
        if source is None:
            continue
        reviewed = source.get("quantities", {})
        if not isinstance(reviewed, dict):
            report["holds"].append("SOURCE_QUANTITIES_NOT_REVIEWED:" + source_id)
            continue
        for name, row in normalized.items():
            if row["source_id"] != source_id or row["basis"] == "research_assumption":
                continue
            if name not in reviewed:
                report["holds"].append("SOURCE_QUANTITY_NOT_REVIEWED:" + source_id + ":" + name)
                continue
            try:
                value = _quantity(reviewed[name], SPECS[name], "source:" + name)
                if not _same_value(row["value"], value["value"]):
                    report["errors"].append("SOURCE_VALUE_MISMATCH:" + name)
                # A density/viscosity value belongs to a property state, not just
                # a model name. Changing T/S/p cannot silently retain a sourced
                # property from the former state as if it had been recalculated.
                if name in ("rho", "nu", "mu"):
                    for state_name in ("T", "S", "p_abs"):
                        if state_name not in reviewed:
                            report["holds"].append("SOURCE_PROPERTY_STATE_NOT_REVIEWED:" + source_id + ":" + state_name)
                            continue
                        state = _quantity(reviewed[state_name], SPECS[state_name], "source-state:" + state_name)
                        if not _same_value(values[state_name], state["value"]):
                            report["errors"].append("SOURCE_PROPERTY_STATE_MISMATCH:" + name + ":" + state_name)
            except ValueError as exc:
                report["errors"].append(str(exc))
    if report["errors"]:
        return report
    try:
        area = math.pi * (values["D"] / 2)**2
        velocity = values["Q_target"] / area
        dynamic = values["rho"] * velocity**2 / 2
        reference = {"target_Q_m3_s": values["Q_target"], "reference_area_m2": area,
                     "reference_velocity_m_s": velocity, "reference_dynamic_pressure_Pa": dynamic,
                     "reference_Re": velocity * values["D"] / values["nu"],
                     "limit_equivalent_dp_Pa": values["K_limit"] * dynamic}
        if not all(math.isfinite(v) and v > 0 for v in reference.values()):
            raise ValueError("unsupported floating-point range")
        report["reference"] = reference
    except (OverflowError, ZeroDivisionError, ValueError):
        report["errors"].append("ARITHMETIC_NUMERIC_RANGE_UNSUPPORTED")
        return report
    _observations(candidate, source_evidence, values, report)
    report["errors"] = sorted(set(report["errors"]))
    report["holds"] = sorted(set(report["holds"]))
    report["contract_valid"] = not report["errors"]
    if report["errors"]:
        report["status"] = "BLOCKED"
    elif report["holds"]:
        report["status"] = "CONDITIONAL_ARITHMETIC"
    elif report["declared_research_assumptions"]:
        report["status"] = "SOURCE_CONTEXT_BOUND_CONDITIONAL_ARITHMETIC"
    else:
        report["status"] = "SOURCE_BOUND_ARITHMETIC"
    if not any("SOURCE_" in item and any(word in item for word in ("PIN", "BYTES", "HASH", "NOT_LOADED"))
               for item in report["errors"] + report["holds"]):
        report["source_identity_status"] = "BYTES_VERIFIED_BY_CALLER"
    if not any("SOURCE_" in item or "OBSERVATION_" in item for item in report["errors"] + report["holds"]):
        report["semantic_status"] = ("SOURCE_CONTEXT_REVIEWED_ASSUMPTIONS_EXPLICIT"
                                     if report["declared_research_assumptions"]
                                     else "REVIEWED_SOURCE_FIELDS_MATCH_CONTRACT")
    return report
