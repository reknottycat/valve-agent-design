"""Strict standard-library loader, validator and query helper for product-catalog v1."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _invalid_constant(token):
    raise ValueError(f"non-finite JSON number {token}")


_SPEC = Path(__file__).with_name("product-catalog.schema.json").read_bytes()
if sha256(_SPEC).hexdigest() != "f0b7f997ead57d96eec29481325f7dae3a3ac9e9b43e12869adead99d94ed819":
    raise ValueError("PRODUCT_CATALOG_SCHEMA_DRIFT")
_SCHEMA = json.loads(_SPEC.decode("utf-8"), object_pairs_hook=_unique_object)

_VALIDATED_STATUSES = ("CONFIRMED", "DERIVED")
_UNRESOLVED_STATUSES = ("UNKNOWN", "HOLD")


class CatalogError(ValueError):
    """Catalog load or validation failure with locatable issues."""

    def __init__(self, issues):
        self.issues = list(issues)
        super().__init__(
            "; ".join(f"{code} {path}: {detail}" for code, path, detail in self.issues)
        )


def _is_type(value, name):
    if name == "null":
        return value is None
    if name == "boolean":
        return type(value) is bool
    if name == "integer":
        return type(value) is int
    if name == "number":
        return type(value) in (int, float)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    return False


def _type_label(value):
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "integer"
    if type(value) is float:
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _add(issues, code, path, detail):
    issues.append((code, path, detail))


def _check(value, rule, path, issues):
    if "$ref" in rule:
        ref = rule["$ref"]
        if not ref.startswith("#/$defs/"):
            raise ValueError(f"unsupported schema reference {ref!r}")
        target = _SCHEMA["$defs"][ref.removeprefix("#/$defs/")]
        if len(rule) > 1:
            target = {**target, **{key: item for key, item in rule.items() if key != "$ref"}}
        _check(value, target, path, issues)
        return

    expected = rule.get("type")
    if expected is not None:
        names = expected if isinstance(expected, list) else [expected]
        if not any(_is_type(value, name) for name in names):
            _add(
                issues,
                "SCHEMA_TYPE",
                path,
                f"expected {' or '.join(names)}, got {_type_label(value)}",
            )
            return

    if "const" in rule:
        target = rule["const"]
        if value != target or isinstance(target, bool) != isinstance(value, bool):
            _add(issues, "SCHEMA_CONST", path, f"expected {target!r}, got {value!r}")

    if "enum" in rule and not any(
        value == option and type(value) is type(option) for option in rule["enum"]
    ):
        _add(issues, "SCHEMA_ENUM", path, f"invalid value {value!r}; expected one of {rule['enum']}")

    if isinstance(value, dict):
        properties = rule.get("properties", {})
        for key in rule.get("required", []):
            if key not in value:
                _add(issues, "MISSING_FIELD", f"{path}.{key}", f"required field {key!r} is missing")
        extras = rule.get("additionalProperties", True)
        for key, item in value.items():
            child = f"{path}.{key}"
            if key in properties:
                _check(item, properties[key], child, issues)
            elif extras is False:
                _add(issues, "EXTRA_FIELD", child, f"field {key!r} is not allowed")
            elif isinstance(extras, dict):
                _check(item, extras, child, issues)
        return

    if isinstance(value, list):
        minimum = rule.get("minItems")
        if minimum is not None and len(value) < minimum:
            _add(
                issues,
                "TOO_FEW_ITEMS",
                path,
                f"expected at least {minimum} item(s), got {len(value)}",
            )
        maximum = rule.get("maxItems")
        if maximum is not None and len(value) > maximum:
            _add(
                issues,
                "TOO_MANY_ITEMS",
                path,
                f"expected at most {maximum} item(s), got {len(value)}",
            )
        if rule.get("uniqueItems"):
            seen = set()
            for index, item in enumerate(value):
                key = (
                    item
                    if isinstance(item, (str, int, float, bool, type(None)))
                    else json.dumps(item, ensure_ascii=False, sort_keys=True)
                )
                if key in seen:
                    _add(issues, "DUPLICATE_ITEM", f"{path}[{index}]", f"duplicate item {item!r}")
                seen.add(key)
        item_rule = rule.get("items")
        if isinstance(item_rule, dict):
            for index, item in enumerate(value):
                _check(item, item_rule, f"{path}[{index}]", issues)
        return

    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            _add(issues, "INVALID_UNICODE", path, "string contains an unpaired surrogate")
        minimum = rule.get("minLength")
        if minimum is not None and len(value) < minimum:
            _add(issues, "STRING_TOO_SHORT", path, f"expected at least {minimum} character(s)")
        pattern = rule.get("pattern")
        if pattern is not None and re.fullmatch(pattern, value) is None:
            _add(issues, "SCHEMA_PATTERN", path, f"string {value!r} does not match required pattern")
        return

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            _add(issues, "NON_FINITE_NUMBER", path, "number is not finite")
        minimum = rule.get("minimum")
        if minimum is not None and value < minimum:
            _add(issues, "BELOW_MINIMUM", path, f"{value!r} is below minimum {minimum!r}")


def _check_refs(refs, path, known, code, label, issues):
    for index, ref in enumerate(refs):
        if ref not in known:
            _add(issues, code, f"{path}[{index}]", f"unknown {label} id {ref!r}")


def _index_records(records, collection, label, issues):
    index = {}
    first_seen = {}
    for position, record in enumerate(records):
        key = record["id"]
        if key in first_seen:
            _add(
                issues,
                "DUPLICATE_ID",
                f"$.{collection}[{position}].id",
                f"duplicate {label} id {key!r}; first at $.{collection}[{first_seen[key]}].id",
            )
        else:
            first_seen[key] = position
            index[key] = record
    return index


def _validate_claim(claim, path, evidence, issues):
    _check_refs(
        claim["evidence"],
        f"{path}.evidence",
        evidence,
        "DANGLING_EVIDENCE_REF",
        "evidence",
        issues,
    )
    status = claim["status"]
    if status in _UNRESOLVED_STATUSES:
        if claim["value"] is not None:
            _add(
                issues,
                "UNRESOLVED_VALUE_PRESENT",
                f"{path}.value",
                f"{status} claim must keep value null instead of {claim['value']!r}",
            )
        if claim["unit"] is not None:
            _add(
                issues,
                "UNRESOLVED_UNIT_PRESENT",
                f"{path}.unit",
                f"{status} claim must keep unit null instead of {claim['unit']!r}",
            )
    elif claim["value"] is None:
        _add(
            issues,
            "NULL_VALUE_REQUIRES_UNKNOWN_OR_HOLD",
            f"{path}.value",
            f"{status} claim requires a concrete value",
        )
    if status in _VALIDATED_STATUSES and not claim["evidence"]:
        _add(
            issues,
            "EVIDENCE_REQUIRED",
            f"{path}.evidence",
            f"{status} claim requires at least one evidence reference",
        )


def _validate_object_status(record, claims, path, issues):
    if record["status"] not in _VALIDATED_STATUSES:
        return
    weak = [
        f"{name}={claim['status']}"
        for name, claim in claims
        if claim["status"] not in _VALIDATED_STATUSES
    ]
    if weak:
        _add(
            issues,
            "STATUS_OVERSTATED",
            f"{path}.status",
            f"{record['status']} object may only contain CONFIRMED/DERIVED claims; found "
            + ", ".join(weak),
        )


def _verify_evidence_file(record, position, root, issues):
    raw = record["path"]
    path = f"$.evidence[{position}].path"
    parts = raw.split("/")
    if raw.startswith("/") or "\\" in raw or any(part in ("", ".", "..") for part in parts):
        _add(
            issues,
            "INVALID_EVIDENCE_PATH",
            path,
            f"evidence path must be a clean relative POSIX path: {raw!r}",
        )
        return
    base = Path(root).resolve()
    candidate = base / raw
    try:
        if candidate.is_symlink():
            _add(issues, "EVIDENCE_PATH_SYMLINK", path, f"evidence path must not be a symlink: {raw}")
            return
        resolved = candidate.resolve()
        if not resolved.is_relative_to(base):
            _add(issues, "EVIDENCE_PATH_ESCAPES_ROOT", path, f"evidence path escapes root: {raw}")
            return
        if not resolved.is_file():
            _add(issues, "EVIDENCE_PATH_MISSING", path, f"evidence file not found: {raw}")
            return
        data = resolved.read_bytes()
    except OSError as exc:
        _add(issues, "EVIDENCE_READ_ERROR", path, f"cannot read evidence {raw}: {exc}")
        return
    actual = sha256(data).hexdigest()
    if actual != record["sha256"]:
        _add(
            issues,
            "EVIDENCE_SHA256_MISMATCH",
            f"$.evidence[{position}].sha256",
            f"sha256 mismatch for {raw}: expected {record['sha256']}, got {actual}",
        )


def _validate_semantics(catalog, root, verify_files, issues):
    evidence = _index_records(catalog["evidence"], "evidence", "evidence", issues)
    standards = _index_records(catalog["standards"], "standards", "standard", issues)
    families = _index_records(catalog["families"], "families", "family", issues)
    series_index = _index_records(catalog["series"], "series", "series", issues)
    specs = _index_records(catalog["specs"], "specs", "spec", issues)

    if verify_files and root is not None:
        for position, record in enumerate(catalog["evidence"]):
            _verify_evidence_file(record, position, root, issues)

    for position, standard in enumerate(catalog["standards"]):
        _check_refs(
            standard["evidence"],
            f"$.standards[{position}].evidence",
            evidence,
            "DANGLING_EVIDENCE_REF",
            "evidence",
            issues,
        )

    for position, family in enumerate(catalog["families"]):
        path = f"$.families[{position}]"
        _validate_claim(family["name"], f"{path}.name", evidence, issues)
        _check_refs(
            family["evidence"],
            f"{path}.evidence",
            evidence,
            "DANGLING_EVIDENCE_REF",
            "evidence",
            issues,
        )
        _check_refs(
            family["standard_refs"],
            f"{path}.standard_refs",
            standards,
            "DANGLING_STANDARD_REF",
            "standard",
            issues,
        )
        _validate_object_status(family, [("name", family["name"])], path, issues)

    for position, series in enumerate(catalog["series"]):
        path = f"$.series[{position}]"
        if series["family_id"] not in families:
            _add(
                issues,
                "DANGLING_FAMILY_REF",
                f"{path}.family_id",
                f"unknown family id {series['family_id']!r}",
            )
        _validate_claim(series["name"], f"{path}.name", evidence, issues)
        _check_refs(
            series["evidence"],
            f"{path}.evidence",
            evidence,
            "DANGLING_EVIDENCE_REF",
            "evidence",
            issues,
        )
        _check_refs(
            series["standard_refs"],
            f"{path}.standard_refs",
            standards,
            "DANGLING_STANDARD_REF",
            "standard",
            issues,
        )
        _validate_object_status(series, [("name", series["name"])], path, issues)

    for position, spec in enumerate(catalog["specs"]):
        path = f"$.specs[{position}]"
        if spec["series_id"] not in series_index:
            _add(
                issues,
                "DANGLING_SERIES_REF",
                f"{path}.series_id",
                f"unknown series id {spec['series_id']!r}",
            )
        _validate_claim(spec["name"], f"{path}.name", evidence, issues)
        _check_refs(
            spec["evidence"],
            f"{path}.evidence",
            evidence,
            "DANGLING_EVIDENCE_REF",
            "evidence",
            issues,
        )
        _check_refs(
            spec["standard_refs"],
            f"{path}.standard_refs",
            standards,
            "DANGLING_STANDARD_REF",
            "standard",
            issues,
        )
        claims = [("name", spec["name"])]
        for field_name, claim in spec["fields"].items():
            _validate_claim(claim, f"{path}.fields.{field_name}", evidence, issues)
            claims.append((field_name, claim))
        _validate_object_status(spec, claims, path, issues)


def validate(catalog, root=None, *, verify_files=True):
    """Return a list of (code, json_path, detail) issues; an empty list means valid."""
    if not isinstance(catalog, dict):
        return [("SCHEMA_TYPE", "$", f"catalog must be a JSON object, got {_type_label(catalog)}")]
    issues = []
    _check(catalog, _SCHEMA, "$", issues)
    if issues:
        return issues
    _validate_semantics(catalog, Path(root) if root is not None else None, verify_files, issues)
    return issues


def default_root(catalog_path):
    """Locate the workspace root for evidence paths, falling back to the catalog folder."""
    start = Path(catalog_path).resolve().parent
    for candidate in (start, *start.parents):
        if (candidate / "inputs").is_dir() and (candidate / "outputs").is_dir():
            return candidate
    return start


def load(path, *, root=None, verify_files=True):
    """Strictly read and validate a catalog JSON file; raise CatalogError on failure."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        catalog = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise CatalogError([("LOAD_ERROR", "$", f"cannot load product catalog {path}: {exc}")]) from exc
    if root is None:
        root = default_root(path)
    issues = validate(catalog, root=root, verify_files=verify_files)
    if issues:
        raise CatalogError(issues)
    return catalog


def find_family(catalog, family_id):
    return next((item for item in catalog.get("families", []) if item.get("id") == family_id), None)


def find_series(catalog, series_id):
    return next((item for item in catalog.get("series", []) if item.get("id") == series_id), None)


def find_spec(catalog, spec_id):
    return next((item for item in catalog.get("specs", []) if item.get("id") == spec_id), None)


def query(catalog, record_id, kind=None):
    """Look up a family, series or spec by stable id; kind is optional family/series/spec."""
    finders = {
        "family": find_family,
        "series": find_series,
        "spec": find_spec,
    }
    if kind is not None:
        return finders[kind](catalog, record_id)
    for finder in finders.values():
        found = finder(catalog, record_id)
        if found is not None:
            return found
    return None


def _parser():
    parser = argparse.ArgumentParser(
        description="Validate a product-catalog v1 JSON file and optionally query records by id."
    )
    parser.add_argument("catalog", help="Path to catalog.json")
    parser.add_argument(
        "--root",
        help="Workspace root for evidence paths (detected from the catalog path when omitted)",
    )
    parser.add_argument("--kind", choices=("family", "series", "spec"), help="Record kind to query")
    parser.add_argument("--id", dest="record_id", help="Stable id to query")
    parser.add_argument(
        "--no-verify-files",
        action="store_true",
        help="Skip on-disk evidence existence and sha256 verification",
    )
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    if (args.kind is None) != (args.record_id is None):
        parser.error("--kind and --id must be used together")
    try:
        catalog = load(args.catalog, root=args.root, verify_files=not args.no_verify_files)
    except CatalogError as exc:
        for code, path, detail in exc.issues:
            print(f"{code} {path}: {detail}", file=sys.stderr)
        return 2
    if args.record_id is not None:
        record = query(catalog, args.record_id, args.kind)
        if record is None:
            print(f"NOT_FOUND kind={args.kind} id={args.record_id}", file=sys.stderr)
            return 2
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0
    print(
        "PRODUCT_CATALOG_VALID "
        f"revision={catalog['revision']} "
        f"families={len(catalog['families'])} "
        f"series={len(catalog['series'])} "
        f"specs={len(catalog['specs'])} "
        f"status={catalog['status']} {catalog['transfer']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
