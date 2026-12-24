"""Parameter, rule, template and HOLD/no-transfer semantics."""
import argparse
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_schema import load_graph

USABLE = {"CONFIRMED", "DERIVED"}


def _decimal(text):
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def check(graph):
    errors = []
    warnings = []
    nodes = {node["id"]: node for node in graph["nodes"]}
    params = {nid: n for nid, n in nodes.items() if n["kind"] == "Parameter"}

    keys = defaultdict(set)
    aliases = defaultdict(set)
    quantities = defaultdict(set)
    for pid, param in params.items():
        scope = (param["config"], param["target"], param["state"])
        keys[(scope, param["feature"], param["quantity"])].add(pid)
        quantities[(scope, param["quantity"])].add(pid)
        for alias in param["aliases"]:
            if pid in aliases[(scope, alias)]:
                errors.append(f"PARAMETER_ALIAS_DUPLICATE {pid} {alias}")
            aliases[(scope, alias)].add(pid)
        if param["status"] in USABLE:
            if _decimal(param["value"]) is None:
                errors.append(f"PARAMETER_VALUE {pid} missing_or_invalid")
            for field in ("state", "feature", "quantity", "unit", "datum"):
                if param[field].strip() in {"", "UNKNOWN"}:
                    errors.append(f"PARAMETER_UNDEFINED {pid} {field}")
        elif param["value"] and _decimal(param["value"]) is None:
            errors.append(f"PARAMETER_VALUE {pid} invalid")
        if param["status"] in {"HOLD", "UNKNOWN", "STALE"}:
            warnings.append(f"PARAMETER_{param['status']} {pid}")

    for (_, feature, quantity), ids in keys.items():
        if len(ids) > 1:
            for pid in sorted(ids):
                errors.append(f"PARAMETER_DUPLICATE {pid} {feature}/{quantity}")
    for (scope, name), ids in aliases.items():
        owners = set(ids) | quantities[(scope, name)]
        if name in nodes:
            owners.add(name)
        if len(owners) > 1:
            for pid in sorted(ids):
                errors.append(f"PARAMETER_ALIAS_AMBIGUOUS {pid} {name}")

    for node in nodes.values():
        if node["kind"] not in {"DrawingLink", "ProcessInspectionLink"}:
            continue
        used = set()
        for use in node["uses"]:
            pid = use["parameter"]
            if pid in used:
                errors.append(f"USE_DUPLICATE {node['id']} {pid}")
            used.add(pid)
            param = params.get(pid)
            if param is None:
                errors.append(f"USE_PARAMETER {node['id']} {pid}")
                continue
            if param["config"] != node["config"]:
                errors.append(f"USE_CONFIG {node['id']} {pid}")
            if not (node["state"] == use["state"] == param["state"]):
                errors.append(f"PARAMETER_STATE {node['id']} {pid}")
            for field in ("unit", "datum"):
                if use[field] != param[field]:
                    errors.append(f"USE_{field.upper()} {node['id']} {pid}")
            use_value = _decimal(use["value"])
            param_value = _decimal(param["value"])
            if use_value is None or param_value is None or use_value != param_value:
                errors.append(f"USE_VALUE {node['id']} {pid}")
            if param["status"] not in USABLE and node["status"] in USABLE:
                errors.append(f"HOLD_VALUE_USED_AS_CONFIRMED {node['id']} {pid} {param['status']}")

    for node in nodes.values():
        if node["kind"] == "Rule":
            if node["status"] in USABLE and node["authority"] in {"STUDY_ASSUMPTION", "STUDY_CANDIDATE"}:
                warnings.append(f"RULE_STUDY_AUTHORITY {node['id']} {node['authority']}")
            if node["confidence"] < 60:
                warnings.append(f"RULE_LOW_CONFIDENCE {node['id']} {node['confidence']}")
            if node["rule_kind"] == "FORMULA" and not node.get("expression", "").strip():
                errors.append(f"RULE_FORMULA_NO_EXPRESSION {node['id']}")
        elif node["kind"] == "DrawingTemplate":
            if not node["view_slots"]:
                errors.append(f"TEMPLATE_NO_VIEW_SLOTS {node['id']}")
            if node["status"] in USABLE and "仅取布局" in node["usage"]:
                warnings.append(f"TEMPLATE_LAYOUT_ONLY {node['id']}")
        elif node["kind"] == "Issue" and node["status"] in USABLE:
            warnings.append(f"ISSUE_ACTIVE_CONFIRMED {node['id']}")

    counts = Counter(node["status"] for node in nodes.values())
    if counts.get("HOLD") or counts.get("UNKNOWN") or counts.get("ASSUMED"):
        warnings.append(
            "STATUS_COUNTS "
            + " ".join(f"{key}={counts[key]}" for key in sorted(counts) if key in {"HOLD", "UNKNOWN", "ASSUMED"})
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
    print(f"SEMANTICS {'FAIL' if errors else 'OK'} errors={len(errors)} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
