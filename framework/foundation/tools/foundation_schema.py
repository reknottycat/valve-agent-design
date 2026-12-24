"""Structure and loading checks for the rd-foundation/0.1 graph.

The JSON Schema in schema/foundation-graph.schema.json documents the same
contract for other tools. This module uses only the Python standard library.
"""
import json
import math
import re
from pathlib import Path

SCHEMA_ID = "rd-foundation/0.1"
STATUSES = {"CONFIRMED", "DERIVED", "ASSUMED", "HOLD", "UNKNOWN", "STALE"}
CONFIG_SCOPED = {
    "PartRevision",
    "AssemblyOccurrence",
    "DrawingLink",
    "BOMRow",
    "ProcessInspectionLink",
    "Parameter",
    "Issue",
}
COMMON_FIELDS = {
    "id",
    "kind",
    "config",
    "status",
    "evidence",
    "depends",
    "confidence",
    "confidence_basis",
}
KIND_FIELDS = {
    "Product": {"name", "family", "specification"},
    "Configuration": {"product", "scope", "state", "mass_basis", "total_mass_kg"},
    "Evidence": {"path", "sha256", "locator"},
    "PartRevision": {
        "part",
        "revision",
        "state",
        "model",
        "material",
        "mass_basis",
        "unit_mass_kg",
        "role",
        "count_unit",
    },
    "AssemblyOccurrence": {
        "target",
        "state",
        "model_sha256",
        "assembly",
        "occurrence",
        "transform",
        "quantity",
    },
    "DrawingLink": {
        "target",
        "state",
        "model_sha256",
        "drawing",
        "revision",
        "native",
        "pdf",
        "view",
        "references",
        "uses",
    },
    "BOMRow": {
        "target",
        "state",
        "model_sha256",
        "qty",
        "unit",
        "material",
        "mass_basis",
        "unit_mass_kg",
        "total_mass_kg",
    },
    "ProcessInspectionLink": {
        "target",
        "state",
        "model_sha256",
        "drawing_link",
        "process",
        "inspection",
        "uses",
    },
    "Parameter": {
        "target",
        "state",
        "feature",
        "quantity",
        "unit",
        "datum",
        "value",
        "aliases",
    },
    "Issue": {"affected", "owner", "disposition", "reopen", "review_sources"},
    "Rule": {
        "rule_kind",
        "statement",
        "expression",
        "scope",
        "authority",
        "confidence",
        "confidence_basis",
    },
    "DrawingTemplate": {
        "product",
        "part_family",
        "layout_sample",
        "sample_sha256",
        "layout_asset",
        "view_slots",
        "current_drawing",
        "title_bar",
        "tech_header",
        "dimension_count",
        "state",
        "source_model_sha256",
        "usage",
    },
}
REQUIRED = {
    "Product": {"name"},
    "Configuration": {"product", "scope", "state", "mass_basis", "total_mass_kg"},
    "Evidence": {"path", "sha256", "locator"},
    "PartRevision": {
        "part",
        "revision",
        "state",
        "model",
        "material",
        "mass_basis",
        "unit_mass_kg",
    },
    "AssemblyOccurrence": {
        "target",
        "state",
        "model_sha256",
        "assembly",
        "occurrence",
        "transform",
        "quantity",
    },
    "DrawingLink": {
        "target",
        "state",
        "model_sha256",
        "drawing",
        "revision",
        "native",
        "pdf",
        "view",
        "references",
        "uses",
    },
    "BOMRow": {
        "target",
        "state",
        "model_sha256",
        "qty",
        "unit",
        "material",
        "mass_basis",
        "unit_mass_kg",
        "total_mass_kg",
    },
    "ProcessInspectionLink": {
        "target",
        "state",
        "model_sha256",
        "drawing_link",
        "process",
        "inspection",
        "uses",
    },
    "Parameter": {
        "target",
        "state",
        "feature",
        "quantity",
        "unit",
        "datum",
        "value",
        "aliases",
    },
    "Issue": {"affected", "owner", "disposition", "reopen"},
    "Rule": {
        "rule_kind",
        "statement",
        "scope",
        "authority",
        "confidence",
        "confidence_basis",
    },
    "DrawingTemplate": {
        "product",
        "part_family",
        "layout_sample",
        "sample_sha256",
        "layout_asset",
        "view_slots",
        "current_drawing",
        "title_bar",
        "tech_header",
        "dimension_count",
        "state",
        "source_model_sha256",
        "usage",
    },
}
KINDS = set(KIND_FIELDS)
SHA = re.compile(r"^[0-9a-f]{64}$")
MASS = re.compile(r"^([0-9]+(\.[0-9]+)?)?$")
DECIMAL = re.compile(r"^([+-]?[0-9]+(\.[0-9]+)?)?$")
USE_VALUE = re.compile(r"^[+-]?[0-9]+(\.[0-9]+)?$")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _invalid_constant(token):
    raise ValueError(f"non-finite JSON number {token}")


def load_json(path):
    path = Path(path)
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc


def _is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


def _check_string_list(node, field, errors, prefix, *, nonempty=False):
    value = node.get(field)
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        errors.append(f"{prefix}.{field} must be a list of non-empty strings")
        return
    if len(set(value)) != len(value):
        errors.append(f"{prefix}.{field} has duplicate items")
    if nonempty and not value:
        errors.append(f"{prefix}.{field} must not be empty")


def validate_structure(graph):
    errors = []
    if not isinstance(graph, dict):
        return ["TOP_NOT_OBJECT"]
    for field in ("schema", "revision", "usage", "transfer", "nodes"):
        if field not in graph:
            errors.append(f"MISSING_TOP_FIELD: {field}")
    if graph.get("schema") != SCHEMA_ID:
        errors.append(f"BAD_SCHEMA_ID: {graph.get('schema')!r}")
    if graph.get("transfer") != "NO_TRANSFER":
        errors.append("TRANSFER_MUST_BE_NO_TRANSFER")
    for field in ("revision", "usage"):
        if not _is_text(graph.get(field)):
            errors.append(f"BAD_TOP_FIELD: {field}")
    nodes = graph.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append("NODES_MUST_BE_NONEMPTY_LIST")
        return errors

    seen = set()
    for index, node in enumerate(nodes):
        prefix = f"nodes[{index}]"
        if not isinstance(node, dict):
            errors.append(f"{prefix} must be an object")
            continue
        for field in ("id", "kind", "config", "status", "evidence", "depends"):
            if field not in node:
                errors.append(f"{prefix}.{field} missing")
        node_id = node.get("id")
        if not _is_text(node_id):
            errors.append(f"{prefix}.id must be a non-empty string")
        elif node_id in seen:
            errors.append(f"DUPLICATE_ID: {node_id}")
        else:
            seen.add(node_id)
        kind = node.get("kind")
        if kind not in KINDS:
            errors.append(f"{prefix}.kind unknown: {kind!r}")
            continue
        if node.get("status") not in STATUSES:
            errors.append(f"{prefix}.status invalid: {node.get('status')!r}")
        config = node.get("config")
        if not isinstance(config, str):
            errors.append(f"{prefix}.config must be a string")
        elif kind in {"Product", "Evidence"} and config != "":
            errors.append(f"{prefix}.config must be empty for {kind}")
        elif kind == "Configuration" and config != node_id:
            errors.append(f"{prefix}.config must equal id for Configuration")
        elif kind in CONFIG_SCOPED and not config:
            errors.append(f"{prefix}.config must be non-empty for {kind}")
        _check_string_list(node, "evidence", errors, prefix)
        _check_string_list(node, "depends", errors, prefix)
        if node_id in (node.get("depends") or []):
            errors.append(f"{prefix}.depends contains self")
        if kind != "Evidence" and not node.get("evidence"):
            errors.append(f"{prefix}.evidence must not be empty for {kind}")
        if "confidence" in node or "confidence_basis" in node:
            confidence = node.get("confidence")
            if type(confidence) is not int or not 0 <= confidence <= 100:
                errors.append(f"{prefix}.confidence must be an integer 0..100")
            if not _is_text(node.get("confidence_basis")):
                errors.append(f"{prefix}.confidence_basis must be non-empty")
        extra = set(node) - (COMMON_FIELDS | KIND_FIELDS[kind])
        if extra:
            errors.append(f"{prefix} unknown fields: {sorted(extra)}")
        for field in REQUIRED[kind]:
            if field not in node:
                errors.append(f"{prefix}.{field} missing for {kind}")
        if any(field not in node for field in REQUIRED[kind]):
            continue

        if kind == "Product":
            if not _is_text(node["name"]):
                errors.append(f"{prefix}.name must be non-empty")
            for field in ("family", "specification"):
                if field in node and not isinstance(node[field], str):
                    errors.append(f"{prefix}.{field} must be a string")
        elif kind == "Configuration":
            if node["scope"] not in {"assembly", "standalone"}:
                errors.append(f"{prefix}.scope invalid")
            if not _is_text(node["product"]) or not _is_text(node["state"]):
                errors.append(f"{prefix}.product/state must be non-empty")
            if not isinstance(node["mass_basis"], str) or not isinstance(node["total_mass_kg"], str):
                errors.append(f"{prefix}.mass fields must be strings")
            if not MASS.fullmatch(node["total_mass_kg"]):
                errors.append(f"{prefix}.total_mass_kg invalid")
        elif kind == "Evidence":
            if not _is_text(node["path"]) or not _is_text(node["locator"]):
                errors.append(f"{prefix}.path/locator must be non-empty")
            if not isinstance(node["sha256"], str) or not SHA.fullmatch(node["sha256"]):
                errors.append(f"{prefix}.sha256 invalid")
        elif kind == "PartRevision":
            for field in ("part", "revision", "state", "model", "material", "mass_basis"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if not isinstance(node["unit_mass_kg"], str) or not MASS.fullmatch(node["unit_mass_kg"]):
                errors.append(f"{prefix}.unit_mass_kg invalid")
            if "role" in node and node["role"] != "assembly_root":
                errors.append(f"{prefix}.role invalid")
            if "count_unit" in node and not _is_text(node["count_unit"]):
                errors.append(f"{prefix}.count_unit must be non-empty")
        elif kind == "AssemblyOccurrence":
            for field in ("target", "state", "assembly", "occurrence"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if not isinstance(node["model_sha256"], str) or not SHA.fullmatch(node["model_sha256"]):
                errors.append(f"{prefix}.model_sha256 invalid")
            transform = node["transform"]
            if not isinstance(transform, list) or len(transform) != 16 or any(not _is_number(x) for x in transform):
                errors.append(f"{prefix}.transform must be 16 finite numbers")
            if type(node["quantity"]) is not int or node["quantity"] != 1:
                errors.append(f"{prefix}.quantity must be 1")
        elif kind == "DrawingLink":
            for field in ("target", "state", "drawing", "revision", "native", "pdf", "view"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if not isinstance(node["model_sha256"], str) or not SHA.fullmatch(node["model_sha256"]):
                errors.append(f"{prefix}.model_sha256 invalid")
            for field in ("references", "uses"):
                if not isinstance(node[field], list):
                    errors.append(f"{prefix}.{field} must be a list")
            if isinstance(node["references"], list):
                for item in node["references"]:
                    if not isinstance(item, dict) or set(item) != {"drawing", "revision"} or not all(_is_text(item[k]) for k in item):
                        errors.append(f"{prefix}.references item invalid")
            if isinstance(node["uses"], list):
                for item in node["uses"]:
                    if (not isinstance(item, dict)
                            or set(item) != {"parameter", "state", "unit", "datum", "value"}
                            or not all(isinstance(item[k], str) and item[k] for k in ("parameter", "state", "unit", "datum"))
                            or not isinstance(item["value"], str) or not USE_VALUE.fullmatch(item["value"])):
                        errors.append(f"{prefix}.uses item invalid")
        elif kind == "BOMRow":
            for field in ("target", "state", "unit", "material", "mass_basis"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if not isinstance(node["model_sha256"], str) or not SHA.fullmatch(node["model_sha256"]):
                errors.append(f"{prefix}.model_sha256 invalid")
            if type(node["qty"]) is not int or node["qty"] < 1:
                errors.append(f"{prefix}.qty must be a positive integer")
            for field in ("unit_mass_kg", "total_mass_kg"):
                if not isinstance(node[field], str) or not MASS.fullmatch(node[field]):
                    errors.append(f"{prefix}.{field} invalid")
        elif kind == "ProcessInspectionLink":
            for field in ("target", "state", "drawing_link", "process", "inspection"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if not isinstance(node["model_sha256"], str) or not SHA.fullmatch(node["model_sha256"]):
                errors.append(f"{prefix}.model_sha256 invalid")
            if not isinstance(node["uses"], list):
                errors.append(f"{prefix}.uses must be a list")
            else:
                for item in node["uses"]:
                    if (not isinstance(item, dict)
                            or set(item) != {"parameter", "state", "unit", "datum", "value"}
                            or not all(isinstance(item[k], str) and item[k] for k in ("parameter", "state", "unit", "datum"))
                            or not isinstance(item["value"], str) or not USE_VALUE.fullmatch(item["value"])):
                        errors.append(f"{prefix}.uses item invalid")
        elif kind == "Parameter":
            for field in ("target", "state", "feature", "quantity", "unit", "datum"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if not isinstance(node["value"], str) or not DECIMAL.fullmatch(node["value"]):
                errors.append(f"{prefix}.value invalid")
            _check_string_list(node, "aliases", errors, prefix)
        elif kind == "Issue":
            for field in ("owner", "disposition", "reopen"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            _check_string_list(node, "affected", errors, prefix, nonempty=True)
            if "review_sources" in node:
                _check_string_list(node, "review_sources", errors, prefix)
        elif kind == "Rule":
            if node["rule_kind"] not in {"FORMULA", "SELECTION_WINDOW", "CONSTRAINT"}:
                errors.append(f"{prefix}.rule_kind invalid")
            if node["authority"] not in {"STUDY_ASSUMPTION", "STUDY_CANDIDATE", "STANDARD", "CONTRACT", "INTERNAL"}:
                errors.append(f"{prefix}.authority invalid")
            for field in ("statement", "scope", "confidence_basis"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            if type(node["confidence"]) is not int or not 0 <= node["confidence"] <= 100:
                errors.append(f"{prefix}.confidence must be an integer 0..100")
            if "expression" in node and not isinstance(node["expression"], str):
                errors.append(f"{prefix}.expression must be a string")
        elif kind == "DrawingTemplate":
            for field in ("product", "part_family", "layout_sample", "layout_asset", "current_drawing",
                          "title_bar", "tech_header", "state", "usage"):
                if not _is_text(node[field]):
                    errors.append(f"{prefix}.{field} must be non-empty")
            for field in ("sample_sha256", "source_model_sha256"):
                if not isinstance(node[field], str) or not SHA.fullmatch(node[field]):
                    errors.append(f"{prefix}.{field} invalid")
            _check_string_list(node, "view_slots", errors, prefix, nonempty=True)
            if type(node["dimension_count"]) is not int or node["dimension_count"] < 0:
                errors.append(f"{prefix}.dimension_count must be a non-negative integer")
    return errors


def load_graph(path):
    graph = load_json(path)
    errors = validate_structure(graph)
    if errors:
        raise ValueError("; ".join(errors))
    return graph
