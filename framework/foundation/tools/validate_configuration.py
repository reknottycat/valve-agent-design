"""Configuration completeness: occurrences, BOM quantities, units and masses."""
import argparse
import math
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_schema import load_graph

KG_TOL = Decimal("0.000001")


def _rigid(matrix):
    if not isinstance(matrix, list) or len(matrix) != 16:
        return False
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in matrix):
        return False
    if matrix[12] != 1 or any(abs(x) > 1 + 1e-8 for x in matrix[:9]):
        return False
    rows = [matrix[i:i + 3] for i in (0, 3, 6)]
    return all(
        abs(sum(a * b for a, b in zip(u, v)) - int(i == j)) <= 1e-8
        for i, u in enumerate(rows)
        for j, v in enumerate(rows)
    )


def _mass(value):
    if value == "":
        return None
    try:
        parsed = Decimal(value)
    except (InvalidOperation, ValueError):
        return "INVALID"
    return parsed if parsed >= 0 else "INVALID"


def check(graph):
    errors = []
    warnings = []
    nodes = {node["id"]: node for node in graph["nodes"]}
    configs = {nid: n for nid, n in nodes.items() if n["kind"] == "Configuration"}
    by_config = defaultdict(list)
    for node in nodes.values():
        if node["kind"] in {"PartRevision", "AssemblyOccurrence", "BOMRow", "ProcessInspectionLink"}:
            by_config[node["config"]].append(node)

    unknown_mass_configs = []
    for cid, cfg in sorted(configs.items()):
        members = by_config[cid]
        parts = [n for n in members if n["kind"] == "PartRevision"]
        roots = [p for p in parts if p.get("role") == "assembly_root"]
        nonroot = [p for p in parts if p.get("role") != "assembly_root"]
        occurrences = [n for n in members if n["kind"] == "AssemblyOccurrence"]
        bom_rows = [n for n in members if n["kind"] == "BOMRow"]
        part_by_id = {p["id"]: p for p in parts}

        if cfg["scope"] == "standalone":
            if roots:
                errors.append(f"STANDALONE_HAS_ROOT {cid}")
            if len(nonroot) != 1:
                errors.append(f"STANDALONE_PART_COUNT {cid} {len(nonroot)}")
            if occurrences:
                errors.append(f"STANDALONE_HAS_OCCURRENCES {cid} {len(occurrences)}")
            if bom_rows:
                errors.append(f"STANDALONE_HAS_BOM_ROWS {cid} {len(bom_rows)}")
            continue

        if not nonroot:
            errors.append(f"EMPTY_CONFIGURATION {cid}")
        if len(roots) > 1:
            errors.append(f"DUPLICATE_ASSEMBLY_ROOT {cid} {len(roots)}")
        root = roots[0] if roots else None
        if root and root["state"] != cfg["state"]:
            errors.append(f"ASSEMBLY_ROOT_STATE {root['id']} {cid}")

        counts = Counter()
        names = set()
        assemblies = set()
        for occ in occurrences:
            target = part_by_id.get(occ["target"])
            if not target:
                errors.append(f"TARGET_OUTSIDE_CONFIGURATION {occ['id']} {occ['target']}")
                continue
            if target.get("role") == "assembly_root":
                errors.append(f"ASSEMBLY_ROOT_AS_MEMBER {occ['id']} {target['id']}")
                continue
            if occ["state"] != target["state"]:
                errors.append(f"TARGET_STATE {occ['id']} {target['id']}")
            if occ["quantity"] != 1:
                errors.append(f"OCCURRENCE_QUANTITY {occ['id']} expected=1")
            if not _rigid(occ["transform"]):
                errors.append(f"INVALID_TRANSFORM {occ['id']}")
            if occ["occurrence"] in names:
                errors.append(f"DUPLICATE_OCCURRENCE {occ['id']} {occ['occurrence']}")
            names.add(occ["occurrence"])
            assemblies.add(occ["assembly"])
            counts[target["id"]] += 1
        if len(assemblies) > 1:
            errors.append(f"MIXED_ASSEMBLY {cid} {len(assemblies)}")
        if root and assemblies and assemblies != {root["model"]}:
            errors.append(f"ASSEMBLY_ROOT_MODEL {root['id']} {cid}")

        rows_by_target = defaultdict(list)
        for row in bom_rows:
            target = part_by_id.get(row["target"])
            if not target or target.get("role") == "assembly_root":
                errors.append(f"BOM_TARGET_INVALID {row['id']} {row['target']}")
            else:
                rows_by_target[target["id"]].append(row)

        for part in nonroot:
            pid = part["id"]
            count = counts[pid]
            if count == 0:
                errors.append(f"MISSING_OCCURRENCE {pid} {cid}")
            rows = rows_by_target.get(pid, [])
            if not rows:
                errors.append(f"MISSING_BOM_ROW {pid} {cid}")
            elif len(rows) > 1:
                errors.append(f"DUPLICATE_BOM_ROW {pid} {cid}")
            if "count_unit" not in part:
                errors.append(f"MISSING_COUNT_UNIT {pid}")
            for row in rows:
                if row["qty"] != count:
                    errors.append(f"BOM_QUANTITY_MISMATCH {row['id']} qty={row['qty']} instances={count}")
                if row["unit"] != part.get("count_unit"):
                    errors.append(f"BOM_UNIT_MISMATCH {row['id']} {part.get('count_unit')}")
                if row["material"] != part["material"]:
                    errors.append(f"BOM_MATERIAL_MISMATCH {row['id']} {pid}")
                if row["mass_basis"] != part["mass_basis"]:
                    errors.append(f"MASS_BASIS_MISMATCH {row['id']} {pid}")
                unit = _mass(row["unit_mass_kg"])
                total = _mass(row["total_mass_kg"])
                part_mass = _mass(part["unit_mass_kg"])
                if "INVALID" in (unit, total, part_mass):
                    errors.append(f"MASS_INVALID {row['id']} {pid}")
                    continue
                if (unit is None) != (total is None):
                    errors.append(f"MASS_INCONSISTENT {row['id']} {pid}")
                if unit is not None and total is not None:
                    if abs(total - unit * Decimal(row["qty"])) > KG_TOL:
                        errors.append(f"BOM_LINE_MASS_MISMATCH {row['id']} {pid}")
                if part_mass is not None and unit is not None and abs(part_mass - unit) > KG_TOL:
                    errors.append(f"BOM_UNIT_MASS_MISMATCH {row['id']} {pid}")
                if unit is None and total is None:
                    unknown_mass_configs.append(cid)

        if cfg["total_mass_kg"] == "":
            unknown_mass_configs.append(cid)
        else:
            total_cfg = _mass(cfg["total_mass_kg"])
            if total_cfg == "INVALID":
                errors.append(f"CONFIG_MASS_INVALID {cid}")
            elif nonroot and all(_mass(r["total_mass_kg"]) is not None for r in bom_rows):
                calculated = sum(_mass(r["total_mass_kg"]) for r in bom_rows)
                if abs(total_cfg - calculated) > KG_TOL:
                    errors.append(f"CONFIG_MASS_MISMATCH {cid}")
            else:
                unknown_mass_configs.append(cid)

    if unknown_mass_configs:
        warnings.append(
            "MASS_UNKNOWN_CONFIGS " + ",".join(sorted(set(unknown_mass_configs)))
        )
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph")
    args = parser.parse_args(argv)
    try:
        graph = load_graph(args.graph)
    except ValueError as exc:
        print(f"INPUT_ERROR {exc}", file=sys.stderr)
        return 2
    errors, warnings = check(graph)
    for warning in warnings:
        print("WARN", warning)
    for error in errors:
        print("ERROR", error)
    print(f"CONFIGURATION {'FAIL' if errors else 'OK'} errors={len(errors)} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
