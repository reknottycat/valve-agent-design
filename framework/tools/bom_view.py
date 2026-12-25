"""Derive a scoped BOM view from configuration-graph.json. Internal check only.

Reads the controlled configuration graph, aggregates AssemblyOccurrence rows per
Configuration and reconciles them with the existing BOMRow records. Never writes
CAD, plans, drawings, baselines or approvals. NO_TRANSFER: arithmetic closure is
not a material, mass or production conclusion.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_schema


FIELDS = ("row_id", "config", "part", "state", "qty", "unit", "material",
          "mass_basis", "unit_mass_kg", "total_mass_kg", "status", "evidence", "issues")
ISSUE_FIELDS = ("code", "severity", "config", "part", "detail")
COVERAGE_FIELDS = ("scope", "status", "rows", "instances", "detail")

KG_TOL = Decimal("0.000001")
USABLE_SOURCE = {"CONFIRMED", "DERIVED"}
ROW_STATUSES = ("CONFIRMED", "HOLD", "BLOCKED")
PLACEHOLDERS = {"", "unknown", "hold", "stale", "tbd", "?", "-", "待定", "待核", "未知", "未核",
                "n/a", "na", "none"}
MASS_PATTERN = re.compile(r"[0-9]+(?:\.[0-9]+)?")

# Documented project scopes that this graph does not contain. They stay visible
# as COVERAGE_UNKNOWN and are never filled from the local J/B60 configurations.
EXPECTED_CONFIGS = (("J", "J 金属试装"), ("B60", "B60 自由圈"))
UNCOVERED_SCOPES = (
    ("整机全册（22 件号 / 83 实例）",
     "configuration graph 没有整机级 Configuration；不合并 J/B60，不推算整机 BOM 或重量"),
)


def _unknown(text):
    return not isinstance(text, str) or text.strip().casefold() in PLACEHOLDERS


def _mass(raw):
    """Classify a mass string: EMPTY is unknown, never zero; only positive decimals are OK."""
    if raw is None or raw == "":
        return "EMPTY", None
    if not isinstance(raw, str) or not MASS_PATTERN.fullmatch(raw):
        return "INVALID", None
    value = Decimal(raw)
    if value <= 0:
        return "INVALID", None
    return "OK", value


def _fmt(value):
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _model_sha(part, evidence_nodes):
    if part is None:
        return None
    evidence = evidence_nodes.get(part.get("model"))
    if evidence is not None and evidence.get("kind") == "Evidence":
        return evidence.get("sha256")
    return None


def _build_row(cfg, target, state, model_sha, occs, part, bomrow, bomrows_for_target,
               roots, evidence_nodes, row_id, emit):
    """Build one derived row and emit its issues. Returns the row dictionary."""
    row_issue_objects = []
    row_codes = []

    def add(code, severity, detail):
        issue = emit(code, severity, cfg["id"], target, detail)
        row_issue_objects.append(issue)
        if code not in row_codes:
            row_codes.append(code)

    # Quantity is the sum of occurrence quantities. In v1 schema quantity is 1;
    # one occurrence can still mean one pair or one group (unit is not doubled).
    qty = 0
    for occ in occs:
        quantity = occ.get("quantity")
        if type(quantity) is not int or quantity != 1:
            add("OCCURRENCE_QUANTITY", "BLOCK",
                f"{occ.get('id')} quantity={quantity!r}, v1 requires integer 1")
        if type(quantity) is int and quantity > 0:
            qty += quantity

    if part is None:
        code = "ASSEMBLY_ROOT_AS_MEMBER" if (occs and target in roots) else (
            "OCCURRENCE_TARGET_UNKNOWN" if occs else "BOM_TARGET_UNKNOWN")
        add(code, "BLOCK", f"target {target} has no non-root PartRevision in configuration {cfg['id']}")
    elif not occs:
        add("MISSING_OCCURRENCE", "BLOCK",
            f"PartRevision {target} has no AssemblyOccurrence in configuration {cfg['id']}")

    if bomrow is None:
        add("BOM_ROW_MISSING", "BLOCK",
            f"{target} has {len(occs)} occurrence(s) and no BOMRow")
    elif not occs:
        add("BOM_ROW_WITHOUT_OCCURRENCE", "BLOCK",
            f"BOMRow {bomrow['id']} has no AssemblyOccurrence")

    if len(bomrows_for_target) > 1:
        add("BOM_ROW_DUPLICATE", "BLOCK",
            "multiple BOMRow for the same target: " +
            ", ".join(item["id"] for item in bomrows_for_target))

    part_unit = part.get("count_unit") if part is not None else None
    if part_unit and not _unknown(part_unit):
        unit = part_unit
    elif bomrow is not None:
        unit = bomrow["unit"]
        if not _unknown(unit):
            add("COUNT_UNIT_MISSING", "HOLD",
                "PartRevision.count_unit missing; unit taken from BOMRow.unit")
    else:
        unit = ""
    if _unknown(unit):
        add("UNIT_UNKNOWN", "HOLD", f"unit={unit!r}")

    material = bomrow["material"] if bomrow is not None else (
        part["material"] if part is not None else "UNKNOWN")
    if bomrow is not None and part is not None and bomrow["material"] != part["material"]:
        add("BOM_MATERIAL_MISMATCH", "BLOCK",
            f"BOMRow material={bomrow['material']!r} != PartRevision material={part['material']!r}")
    if _unknown(material):
        add("MATERIAL_UNKNOWN", "HOLD", f"material={material!r}")

    mass_basis = bomrow["mass_basis"] if bomrow is not None else (
        part["mass_basis"] if part is not None else "UNKNOWN")
    if bomrow is not None and part is not None and not _unknown(bomrow["mass_basis"]) \
            and not _unknown(part["mass_basis"]) and bomrow["mass_basis"] != part["mass_basis"]:
        add("BOM_MASS_BASIS_MISMATCH", "BLOCK",
            f"BOMRow mass_basis={bomrow['mass_basis']!r} != PartRevision mass_basis={part['mass_basis']!r}")
    if not _unknown(mass_basis) and mass_basis != cfg.get("mass_basis"):
        add("MASS_BASIS_MISMATCH", "BLOCK",
            f"row mass_basis={mass_basis!r} != Configuration mass_basis={cfg.get('mass_basis')!r}")

    unit_raw = bomrow["unit_mass_kg"] if bomrow is not None else (
        part["unit_mass_kg"] if part is not None else "")
    total_raw = bomrow["total_mass_kg"] if bomrow is not None else ""
    unit_state, unit_value = _mass(unit_raw)
    total_state, total_value = _mass(total_raw)
    if unit_state == "INVALID" or total_state == "INVALID":
        add("MASS_INVALID", "BLOCK",
            f"unit_mass_kg={unit_raw!r} total_mass_kg={total_raw!r}; expected positive decimal or empty")

    if part is not None:
        part_state, part_value = _mass(part.get("unit_mass_kg"))
        if unit_state == "OK" and part_state == "OK" and abs(unit_value - part_value) > KG_TOL:
            add("BOM_UNIT_MASS_MISMATCH", "BLOCK",
                f"BOMRow unit_mass_kg={unit_raw} != PartRevision unit_mass_kg={part.get('unit_mass_kg')}")
        if unit_state == "OK" and part_state == "EMPTY":
            add("PART_UNIT_MASS_UNKNOWN", "HOLD",
                "PartRevision unit_mass_kg empty while BOMRow has a value")

    if (unit_state == "OK" and total_state == "EMPTY") or \
            (unit_state == "EMPTY" and total_state == "OK"):
        add("MASS_LINE_INCOMPLETE", "BLOCK",
            f"unit_mass_kg={unit_raw!r}, total_mass_kg={total_raw!r}; both or neither required")

    mass_present = unit_state != "EMPTY" or total_state != "EMPTY"
    if unit_state == "EMPTY" and total_state == "EMPTY":
        add("MASS_UNKNOWN", "HOLD",
            "unit_mass_kg and total_mass_kg empty; retained as UNKNOWN, not 0")
        if _unknown(mass_basis):
            add("MASS_BASIS_UNKNOWN", "HOLD", f"mass_basis={mass_basis!r}")
    elif mass_present and _unknown(mass_basis):
        add("MASS_BASIS_MISSING", "BLOCK", f"mass present but mass_basis={mass_basis!r}")

    if unit_state == "OK" and total_state == "OK":
        expected = unit_value * qty
        if abs(total_value - expected) > KG_TOL:
            add("BOM_LINE_MASS_MISMATCH", "BLOCK",
                f"total_mass_kg {total_raw} != unit_mass_kg {unit_raw} × qty {qty} = {_fmt(expected)} "
                f"(tolerance {_fmt(KG_TOL)} kg)")

    part_sha = _model_sha(part, evidence_nodes)
    if bomrow is not None:
        if bomrow["qty"] != qty:
            add("BOM_QTY_MISMATCH", "BLOCK",
                f"BOMRow {bomrow['id']} qty={bomrow['qty']} != derived qty={qty} "
                f"(occurrences={len(occs)}, sum(quantity)={qty})")
        if not _unknown(unit) and bomrow["unit"] != unit:
            add("BOM_UNIT_MISMATCH", "BLOCK",
                f"BOMRow unit={bomrow['unit']!r} != count_unit {unit!r}; no explicit conversion basis")
        expected_states = {state} if occs else set()
        if part is not None:
            expected_states.add(part.get("state"))
        if expected_states and bomrow.get("state") not in expected_states:
            add("BOM_STATE_MISMATCH", "BLOCK",
                f"BOMRow state={bomrow.get('state')!r} != {sorted(str(s) for s in expected_states)}")
        if model_sha is not None and bomrow.get("model_sha256") != model_sha and part_sha is None:
            add("BOM_MODEL_MISMATCH", "BLOCK",
                f"BOMRow model_sha256={bomrow.get('model_sha256')} != {model_sha}")

    if part is not None:
        if occs and state != part.get("state"):
            add("OCCURRENCE_STATE_MISMATCH", "BLOCK",
                f"occurrence state={state!r} != PartRevision state={part.get('state')!r}")
        if part_sha is None:
            add("PART_MODEL_UNRESOLVED", "HOLD",
                f"PartRevision model={part.get('model')!r} has no Evidence sha256")
        else:
            if occs and model_sha != part_sha:
                add("OCCURRENCE_MODEL_MISMATCH", "BLOCK",
                    f"occurrence model_sha256={model_sha} != part model {part_sha}")
            if bomrow is not None and bomrow.get("model_sha256") != part_sha:
                add("BOM_MODEL_MISMATCH", "BLOCK",
                    f"BOMRow model_sha256={bomrow.get('model_sha256')} != part model {part_sha}")

    sources = [("Configuration", cfg.get("status"))]
    if part is not None:
        sources.append(("PartRevision", part.get("status")))
    if bomrow is not None:
        sources.append(("BOMRow", bomrow.get("status")))
    sources.extend((occ.get("id"), occ.get("status")) for occ in occs)
    for origin, source_status in sources:
        if source_status not in USABLE_SOURCE:
            code = "SOURCE_STATUS_" + str(source_status).upper().replace(" ", "_")
            add(code, "HOLD", f"{origin} status={source_status!r}")

    evidence = set()
    if part is not None:
        evidence.update(part.get("evidence", []))
    if bomrow is not None:
        evidence.update(bomrow.get("evidence", []))
    for occ in occs:
        evidence.update(occ.get("evidence", []))

    severities = {issue["severity"] for issue in row_issue_objects}
    if "BLOCK" in severities:
        status = "BLOCKED"
    elif row_issue_objects:
        status = "HOLD"
    else:
        status = "CONFIRMED"

    return {
        "row_id": row_id,
        "config": cfg["id"],
        "part": target,
        "target": target,
        "state": state,
        "qty": qty,
        "unit": unit,
        "material": material,
        "mass_basis": mass_basis,
        "unit_mass_kg": unit_raw,
        "total_mass_kg": total_raw,
        "status": status,
        "evidence": sorted(evidence),
        "issues": row_codes,
        "bom_row_id": bomrow["id"] if bomrow is not None else "",
        "bom_qty": bomrow["qty"] if bomrow is not None else None,
        "bom_unit": bomrow["unit"] if bomrow is not None else "",
        "occurrence_count": len(occs),
        "occurrence_ids": [occ["id"] for occ in occs],
        "instances": qty,
        "model_sha256": model_sha or "",
    }


def _standalone_parts(cfg, parts, emit):
    summaries = []
    for part in parts.values():
        part_issues = []
        local_issues = []

        def add(code, severity, detail):
            local_issues.append(emit(code, severity, cfg["id"], part["id"], detail))
            if code not in part_issues:
                part_issues.append(code)

        if _unknown(part["material"]):
            add("MATERIAL_UNKNOWN", "HOLD", f"material={part['material']!r}")
        state, _ = _mass(part["unit_mass_kg"])
        if state == "INVALID":
            add("MASS_INVALID", "BLOCK", f"unit_mass_kg={part['unit_mass_kg']!r} invalid")
        elif state == "EMPTY":
            add("MASS_UNKNOWN", "HOLD", "unit_mass_kg empty; retained as UNKNOWN, not 0")
        if state != "EMPTY" and _unknown(part["mass_basis"]):
            add("MASS_BASIS_MISSING", "BLOCK",
                f"mass present but mass_basis={part['mass_basis']!r}")
        elif _unknown(part["mass_basis"]):
            add("MASS_BASIS_UNKNOWN", "HOLD", f"mass_basis={part['mass_basis']!r}")
        if part.get("status") not in USABLE_SOURCE:
            add("SOURCE_STATUS_" + str(part.get("status")).upper().replace(" ", "_"), "HOLD",
                f"PartRevision status={part.get('status')!r}")
        if any(issue["severity"] == "BLOCK" for issue in local_issues):
            status = "BLOCKED"
        elif local_issues:
            status = "HOLD"
        else:
            status = "CONFIRMED"
        summaries.append({
            "part": part["id"],
            "revision": part.get("revision", ""),
            "state": part.get("state", ""),
            "count_unit": part.get("count_unit", ""),
            "material": part["material"],
            "mass_basis": part["mass_basis"],
            "unit_mass_kg": part["unit_mass_kg"],
            "status": status,
            "issues": part_issues,
        })
    return summaries


def _evaluate_config(cfg, members, evidence_nodes, emit):
    cid = cfg["id"]
    parts_all = [n for n in members if n["kind"] == "PartRevision"]
    roots = {n["id"]: n for n in parts_all if n.get("role") == "assembly_root"}
    parts = {n["id"]: n for n in parts_all if n.get("role") != "assembly_root"}
    occurrences = [n for n in members if n["kind"] == "AssemblyOccurrence"]
    bomrows = [n for n in members if n["kind"] == "BOMRow"]
    rows = []

    if cfg["scope"] == "standalone":
        if occurrences or bomrows:
            emit("STANDALONE_SCOPE_VIOLATION", "BLOCK", cid, cid,
                 f"standalone has {len(occurrences)} AssemblyOccurrence and {len(bomrows)} BOMRow")
        if cfg.get("status") not in USABLE_SOURCE:
            emit("SOURCE_STATUS_" + str(cfg.get("status")).upper().replace(" ", "_"),
                 "HOLD", cid, cid, f"Configuration status={cfg.get('status')!r}")
        standalone_parts = _standalone_parts(cfg, parts, emit)
        summary = {
            "config": cid,
            "product": cfg["product"],
            "scope": "standalone",
            "state": cfg["state"],
            "rows": 0,
            "instances": 0,
            "occurrence_count": len(occurrences),
            "bom_rows": len(bomrows),
            "parts": sorted(parts),
            "assembly_root": sorted(roots),
            "standalone_parts": standalone_parts,
            "row_status": {key: 0 for key in ROW_STATUSES},
            "material_unknown_rows": 0,
            "unit_mass_unknown_rows": 0,
            "total_mass_unknown_rows": 0,
            "total_mass_kg": cfg.get("total_mass_kg", ""),
            "mass_basis": cfg["mass_basis"],
            "note": "standalone 单件不产生装配 BOM 行；不并入其它配置，不合计重量",
        }
        return rows, summary

    # Assembly scope: derive targets from PartRevision, BOMRow and occurrence order.
    ordered_targets = []
    seen_targets = set()
    for part in parts_all:
        if part.get("role") == "assembly_root":
            continue
        key = part["id"]
        if key not in seen_targets:
            seen_targets.add(key)
            ordered_targets.append(key)
    for node in members:
        if node["kind"] in ("BOMRow", "AssemblyOccurrence"):
            key = node["target"]
            if key not in seen_targets:
                seen_targets.add(key)
                ordered_targets.append(key)

    occ_groups = {}
    for occ in occurrences:
        key = (occ.get("target"), occ.get("state"), occ.get("model_sha256"))
        occ_groups.setdefault(key, []).append(occ)
    groups_by_target = defaultdict(list)
    for key in occ_groups:
        groups_by_target[key[0]].append(key)
    bom_by_target = defaultdict(list)
    for row in bomrows:
        bom_by_target[row["target"]].append(row)

    for target in ordered_targets:
        part = parts.get(target)
        target_groups = groups_by_target.get(target, [])
        target_boms = bom_by_target.get(target, [])
        part_sha = _model_sha(part, evidence_nodes)
        if target_groups:
            if len(target_groups) > 1:
                emit("OCCURRENCE_SCOPE_SPLIT", "BLOCK", cid, target,
                     f"target {target} has {len(target_groups)} state/model groups; not merged")
            bomrow = target_boms[0] if target_boms else None
            for index, group in enumerate(target_groups):
                _, state, model_sha = group
                occs = occ_groups[group]
                if bomrow is not None and index == 0:
                    row_id = bomrow["id"]
                elif bomrow is not None:
                    row_id = f"{bomrow['id']}:{state}:{str(model_sha)[:12]}"
                elif len(target_groups) == 1:
                    row_id = f"bom-view:{cid}:{target}"
                else:
                    row_id = f"bom-view:{cid}:{target}:{state}:{str(model_sha)[:12]}"
                rows.append(_build_row(cfg, target, state, model_sha, occs, part, bomrow,
                                       target_boms, roots, evidence_nodes, row_id, emit))
        elif target_boms:
            bomrow = target_boms[0]
            state = bomrow.get("state", "")
            model_sha = bomrow.get("model_sha256", "")
            rows.append(_build_row(cfg, target, state, model_sha, [], part, bomrow,
                                   target_boms, roots, evidence_nodes, bomrow["id"], emit))
        elif part is not None:
            state = part.get("state", "")
            model_sha = part_sha or ""
            rows.append(_build_row(cfg, target, state, model_sha, [], part, None,
                                   target_boms, roots, evidence_nodes,
                                   f"bom-view:{cid}:{target}", emit))

    total_raw = cfg.get("total_mass_kg", "")
    total_state, total_value = _mass(total_raw)
    if total_state == "INVALID":
        emit("CONFIG_MASS_INVALID", "BLOCK", cid, cid,
             f"Configuration.total_mass_kg={total_raw!r} invalid")
    elif total_state == "OK":
        row_totals = []
        for row in rows:
            state, value = _mass(row["total_mass_kg"])
            if state != "OK":
                row_totals = None
                break
            row_totals.append(value)
        if row_totals is None:
            emit("CONFIG_TOTAL_MASS_UNPROVEN", "BLOCK", cid, cid,
                 f"Configuration.total_mass_kg={total_raw} 非空但行质量未全知；不确认合计")
        else:
            row_sum = sum(row_totals, Decimal(0))
            if abs(row_sum - total_value) > KG_TOL:
                emit("CONFIG_MASS_MISMATCH", "BLOCK", cid, cid,
                     f"Configuration.total_mass_kg={total_raw} != BOM 行合计 {_fmt(row_sum)}")

    counts = Counter(row["status"] for row in rows)
    summary = {
        "config": cid,
        "product": cfg["product"],
        "scope": "assembly",
        "state": cfg["state"],
        "rows": len(rows),
        "instances": sum(row["qty"] for row in rows),
        "occurrence_count": len(occurrences),
        "bom_rows": len(bomrows),
        "parts": sorted(parts),
        "assembly_root": sorted(roots),
        "row_status": {key: counts.get(key, 0) for key in ROW_STATUSES},
        "material_unknown_rows": sum(1 for row in rows if _unknown(row["material"])),
        "unit_mass_unknown_rows": sum(1 for row in rows if _mass(row["unit_mass_kg"])[0] == "EMPTY"),
        "total_mass_unknown_rows": sum(1 for row in rows if _mass(row["total_mass_kg"])[0] == "EMPTY"),
        "total_mass_kg": cfg.get("total_mass_kg", ""),
        "mass_basis": cfg["mass_basis"],
    }
    return rows, summary


def evaluate(graph):
    """Return a BOM view report for a parsed configuration graph. Does not write files."""
    nodes = graph["nodes"]
    configs = [node for node in nodes if node["kind"] == "Configuration"]
    config_ids = {cfg["id"] for cfg in configs}
    evidence_nodes = {node["id"]: node for node in nodes if node["kind"] == "Evidence"}
    issues = []

    def emit(code, severity, config, part, detail):
        issue = {"code": code, "severity": severity, "config": config, "part": part, "detail": detail}
        issues.append(issue)
        return issue

    if not configs:
        emit("NO_CONFIGURATION", "BLOCK", "", "", "configuration graph has no Configuration node")

    members = defaultdict(list)
    for node in nodes:
        if node["kind"] not in ("PartRevision", "AssemblyOccurrence", "BOMRow"):
            continue
        cid = node.get("config", "")
        if cid not in config_ids:
            emit("INVALID_CONFIG", "BLOCK", cid, node["id"],
                 f"{node['kind']} references unknown configuration {cid!r}")
        else:
            members[cid].append(node)

    rows = []
    config_summaries = []
    for cfg in configs:
        config_rows, summary = _evaluate_config(cfg, members[cfg["id"]], evidence_nodes, emit)
        rows.extend(config_rows)
        config_summaries.append(summary)

    issues.sort(key=lambda item: (0 if item["severity"] == "BLOCK" else 1,
                                  item["config"], item["part"], item["code"], item["detail"]))
    for summary in config_summaries:
        cid = summary["config"]
        summary["closed"] = not any(
            issue["severity"] == "BLOCK" and issue["config"] == cid for issue in issues)
        summary["issues"] = sum(1 for issue in issues if issue["config"] == cid)
        summary["blocking_issues"] = sum(
            1 for issue in issues if issue["config"] == cid and issue["severity"] == "BLOCK")

    coverage = []
    for summary in config_summaries:
        cid = summary["config"]
        if summary["scope"] == "standalone":
            coverage.append({
                "scope": cid,
                "status": "COVERED_STANDALONE" if summary["closed"] else "BLOCKED",
                "rows": 0,
                "instances": 0,
                "detail": "standalone 单件/自由件：无 AssemblyOccurrence、无 BOMRow；不并入装配 BOM 或总重",
            })
        else:
            coverage.append({
                "scope": cid,
                "status": "COVERED" if summary["closed"] else "BLOCKED",
                "rows": summary["rows"],
                "instances": summary["instances"],
                "detail": f"assembly state={summary['state']}：{summary['rows']} 行 / "
                          f"{summary['instances']} 实例；仅在本配置内闭合",
            })
    for cid, label in EXPECTED_CONFIGS:
        if cid not in config_ids:
            coverage.append({
                "scope": cid, "status": "COVERAGE_UNKNOWN", "rows": 0, "instances": 0,
                "detail": f"{label} 不在 configuration graph 中；不推算",
            })
    for scope, detail in UNCOVERED_SCOPES:
        coverage.append({
            "scope": scope, "status": "COVERAGE_UNKNOWN", "rows": 0, "instances": 0,
            "detail": detail,
        })

    closed = not any(issue["severity"] == "BLOCK" for issue in issues)
    row_counts = Counter(row["status"] for row in rows)
    summary = {
        "configurations": len(configs),
        "assembly_configurations": sum(1 for cfg in configs if cfg["scope"] == "assembly"),
        "standalone_configurations": sum(1 for cfg in configs if cfg["scope"] == "standalone"),
        "rows": len(rows),
        "instances": sum(row["qty"] for row in rows),
        "occurrence_count": sum(1 for node in nodes if node["kind"] == "AssemblyOccurrence"),
        "bom_rows": sum(1 for node in nodes if node["kind"] == "BOMRow"),
        "row_status": {key: row_counts.get(key, 0) for key in ROW_STATUSES},
        "issues": len(issues),
        "blocking_issues": sum(1 for issue in issues if issue["severity"] == "BLOCK"),
        "hold_issues": sum(1 for issue in issues if issue["severity"] == "HOLD"),
        "coverage_unknown": sum(1 for item in coverage if item["status"] == "COVERAGE_UNKNOWN"),
        "closed": closed,
    }
    return {
        "schema": "bom-view-v1",
        "status": "INTERNAL_CHECK_ONLY",
        "transfer": "NO_TRANSFER",
        "note": "内部 BOM 核对视图：不批准材料、质量口径或制造；全部 NO_TRANSFER。",
        "graph": {"revision": graph.get("revision", ""), "sha256": ""},
        "fields": list(FIELDS),
        "rows": rows,
        "configurations": config_summaries,
        "coverage": coverage,
        "issues": issues,
        "summary": summary,
        "closed": closed,
    }


def load_graph(path):
    """Load and schema-validate a v1 configuration graph."""
    return config_schema.load(Path(path))


def _write_tsv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(rows)


def write_outputs(out_dir, report):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tsv_rows = []
    for row in report["rows"]:
        tsv_rows.append([
            row["row_id"],
            row["config"],
            row["part"],
            row["state"],
            str(row["qty"]),
            row["unit"],
            row["material"],
            row["mass_basis"],
            row["unit_mass_kg"],
            row["total_mass_kg"],
            row["status"],
            ";".join(row["evidence"]),
            ";".join(row["issues"]),
        ])
    _write_tsv(out / "bom-view.tsv", FIELDS, tsv_rows)
    _write_tsv(out / "issues.tsv", ISSUE_FIELDS,
               ([issue[field] for field in ISSUE_FIELDS] for issue in report["issues"]))
    _write_tsv(out / "coverage.tsv", COVERAGE_FIELDS,
               ([item[field] for field in COVERAGE_FIELDS] for item in report["coverage"]))
    (out / "bom-view.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path, help="configuration-graph.json")
    parser.add_argument("out_dir", type=Path, help="output directory for BOM view files")
    args = parser.parse_args(argv)
    try:
        raw = args.graph.read_bytes()
        graph = config_schema.load(args.graph)
        report = evaluate(graph)
        report["graph"]["sha256"] = hashlib.sha256(raw).hexdigest()
        report["exit_code"] = 0 if report["closed"] else 2
        write_outputs(args.out_dir, report)
    except (OSError, ValueError) as exc:
        print("BOM_VIEW_BLOCKED", exc, file=sys.stderr)
        return 2
    for issue in report["issues"]:
        if issue["severity"] == "BLOCK":
            print("BLOCK", issue["code"], issue["config"], issue["part"], issue["detail"])
    summary = report["summary"]
    print("BOM_VIEW", report["graph"]["revision"],
          "ROWS", summary["rows"], "INSTANCES", summary["instances"],
          "CONFIGS", summary["configurations"], "CLOSED", report["closed"],
          "BLOCKING", summary["blocking_issues"], "HOLD_ISSUES", summary["hold_issues"],
          "COVERAGE_UNKNOWN", summary["coverage_unknown"], "NO_TRANSFER")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
