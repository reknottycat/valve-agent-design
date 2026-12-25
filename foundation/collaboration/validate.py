#!/usr/bin/env python3
"""Validate structured collaboration contracts without third-party packages."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent
SCHEMA_DIR = ROOT / "schema"

SCHEMA_FILES = {
    "handoff": "handoff.schema.json",
    "receipt": "receipt.schema.json",
    "state_transition": "state-transition.schema.json",
    "pr_gate": "pr-gate.schema.json",
    "team": "team.schema.json",
}

KIND_ALIASES = {
    "handoff": "handoff",
    "receipt": "receipt",
    "state_transition": "state_transition",
    "state-transition": "state_transition",
    "pr_gate": "pr_gate",
    "pr-gate": "pr_gate",
    "team": "team",
    "review_decision": "pr_gate",
    "review-decision": "pr_gate",
    "auto": "auto",
}

WARNING = "warning"
ERROR = "error"

CANONICAL_ROLES = {
    "research_manager",
    "mainline",
    "general_architecture",
    "pr_review",
    "design_trace",
    "issue_triage",
    "research_worker",
    "engineering_worker",
    "review_worker",
}

WORKER_ROLES = {"research_worker", "engineering_worker", "review_worker"}
COORDINATOR_ROLES = {"research_manager", "mainline"}

NON_GRANTABLE_ACTIONS = {
    "SELF_REVIEW",
    "SELF_DISPATCH",
    "DUPLICATE_DISPATCH",
    "UNRELATED_FILE_EDIT",
    "UNVERIFIED_RETRY",
    "RELEASE_SIGNOFF",
    "MODEL_OR_DRAWING_WITHOUT_MAINLINE",
}

OWNER_APPROVAL_ACTIONS = {
    "EXTERNAL_SEND",
    "PAYMENT",
    "DELETE_FILES",
    "REWRITE_HISTORY",
    "CHANGE_LIVE_CONFIG",
    "UPDATE_ISSUE_OR_PR",
}

ALWAYS_FORBIDDEN = {
    "SELF_REVIEW",
    "UNVERIFIED_RETRY",
    "RELEASE_SIGNOFF",
    "MODEL_OR_DRAWING_WITHOUT_MAINLINE",
}

REGISTRY_SUFFIXES = (".json", ".jsonl", ".ndjson")
JSONL_SUFFIXES = (".jsonl", ".ndjson")

READ_ONLY_ALLOWED = {
    "READ_REPO",
    "ANALYZE",
    "RUN_LOCAL_CHECKS",
    "WRITE_ARTIFACTS",
}


def add_issue(issues: list[dict[str, str]], path: str, code: str, message: str) -> None:
    issues.append({"path": path, "code": code, "message": message})


def join_path(base: str, key: str) -> str:
    return f"{base}.{key}" if base and base != "$" else f"$.{key}"


def join_index(base: str, index: int) -> str:
    root = base or "$"
    return f"{root}[{index}]"


def json_type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(json_equal(left[key], right[key]) for key in left)
    return left == right


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def valid_date_time(value: str) -> bool:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


class SchemaLoadError(RuntimeError):
    pass


class SchemaStore:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.cache: dict[Path, Any] = {}

    def load(self, path: Path) -> Any:
        path = path.resolve()
        if path not in self.cache:
            try:
                self.cache[path] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise SchemaLoadError(f"cannot load schema {path.name}: {exc}") from exc
        return self.cache[path]

    def resolve_ref(self, ref: str, current_path: Path) -> tuple[Any, Path]:
        file_part, separator, fragment = ref.partition("#")
        if file_part:
            target_path = (current_path.parent / file_part).resolve()
        else:
            target_path = current_path
        node = self.load(target_path)
        if separator and fragment:
            if not fragment.startswith("/"):
                raise SchemaLoadError(f"unsupported schema fragment: {ref}")
            for raw in fragment[1:].split("/"):
                token = raw.replace("~1", "/").replace("~0", "~")
                try:
                    if isinstance(node, list):
                        node = node[int(token)]
                    else:
                        node = node[token]
                except (KeyError, IndexError, ValueError) as exc:
                    raise SchemaLoadError(f"unresolved schema ref: {ref}") from exc
        return node, target_path


def validate_schema(
    value: Any,
    schema: Any,
    current_path: Path,
    instance_path: str,
    store: SchemaStore,
    issues: list[dict[str, str]],
) -> None:
    if schema is True:
        return
    if schema is False:
        add_issue(issues, instance_path, "SCHEMA_FALSE", "value is rejected by schema")
        return
    if not isinstance(schema, dict):
        return

    if "$ref" in schema:
        target, target_path = store.resolve_ref(schema["$ref"], current_path)
        validate_schema(value, target, target_path, instance_path, store, issues)
        remainder = {k: v for k, v in schema.items() if k != "$ref"}
        if any(k in remainder for k in (
            "type", "const", "enum", "pattern", "minLength", "maxLength", "format",
            "minimum", "maximum", "minItems", "maxItems", "uniqueItems", "items",
            "required", "properties", "additionalProperties", "allOf", "anyOf",
            "oneOf", "not",
        )):
            validate_schema(value, remainder, current_path, instance_path, store, issues)
        return

    if "type" in schema:
        expected = schema["type"]
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(matches_type(value, item) for item in expected_types):
            add_issue(
                issues,
                instance_path,
                "TYPE",
                f"expected {'/'.join(expected_types)}, got {json_type_name(value)}",
            )
            return

    if "const" in schema and not json_equal(value, schema["const"]):
        add_issue(issues, instance_path, "CONST", f"must equal {schema['const']!r}")

    if "enum" in schema and not any(json_equal(value, option) for option in schema["enum"]):
        add_issue(issues, instance_path, "ENUM", f"must be one of {schema['enum']!r}")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            add_issue(issues, instance_path, "MIN_LENGTH", f"length must be >= {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            add_issue(issues, instance_path, "MAX_LENGTH", f"length must be <= {schema['maxLength']}")
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], value) is None:
                    add_issue(issues, instance_path, "PATTERN", f"does not match {schema['pattern']!r}")
            except re.error as exc:
                raise SchemaLoadError(f"invalid schema pattern {schema['pattern']!r}: {exc}") from exc
        if schema.get("format") == "date-time" and not valid_date_time(value):
            add_issue(issues, instance_path, "DATE_TIME", "must be an RFC 3339 date-time with timezone")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            add_issue(issues, instance_path, "MINIMUM", f"must be >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            add_issue(issues, instance_path, "MAXIMUM", f"must be <= {schema['maximum']}")

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            add_issue(issues, instance_path, "MIN_ITEMS", f"must contain at least {schema['minItems']} item(s)")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            add_issue(issues, instance_path, "MAX_ITEMS", f"must contain at most {schema['maxItems']} item(s)")
        if schema.get("uniqueItems") is True:
            seen: set[str] = set()
            for index, item in enumerate(value):
                key = canonical_json(item)
                if key in seen:
                    add_issue(issues, join_index(instance_path, index), "UNIQUE_ITEMS", "duplicate item")
                seen.add(key)
        if "items" in schema and isinstance(schema["items"], dict):
            for index, item in enumerate(value):
                validate_schema(item, schema["items"], current_path, join_index(instance_path, index), store, issues)

    if isinstance(value, dict):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            add_issue(issues, instance_path, "MIN_PROPERTIES", f"must contain at least {schema['minProperties']} key(s)")
        if "maxProperties" in schema and len(value) > schema["maxProperties"]:
            add_issue(issues, instance_path, "MAX_PROPERTIES", f"must contain at most {schema['maxProperties']} key(s)")
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                add_issue(issues, join_path(instance_path, key), "REQUIRED", "required field is missing")
        properties = schema.get("properties", {})
        for key, subschema in properties.items():
            if key in value:
                validate_schema(value[key], subschema, current_path, join_path(instance_path, key), store, issues)
        additional = schema.get("additionalProperties", True)
        if additional is False:
            for key in value:
                if key not in properties:
                    add_issue(issues, join_path(instance_path, key), "ADDITIONAL_PROPERTY", "unknown field is not allowed")
        elif isinstance(additional, dict):
            for key in value:
                if key not in properties:
                    validate_schema(value[key], additional, current_path, join_path(instance_path, key), store, issues)

    if "allOf" in schema:
        for subschema in schema["allOf"]:
            validate_schema(value, subschema, current_path, instance_path, store, issues)

    if "anyOf" in schema:
        branch_details: list[str] = []
        matched = False
        for subschema in schema["anyOf"]:
            branch_issues: list[dict[str, str]] = []
            validate_schema(value, subschema, current_path, instance_path, store, branch_issues)
            if not branch_issues:
                matched = True
                break
            if branch_issues:
                branch_details.append(branch_issues[0]["message"])
        if not matched:
            detail = "; ".join(branch_details[:3])
            add_issue(issues, instance_path, "ANY_OF", f"does not match any allowed form ({detail})")

    if "oneOf" in schema:
        matches = 0
        for subschema in schema["oneOf"]:
            branch_issues: list[dict[str, str]] = []
            validate_schema(value, subschema, current_path, instance_path, store, branch_issues)
            if not branch_issues:
                matches += 1
        if matches != 1:
            add_issue(issues, instance_path, "ONE_OF", f"must match exactly one form, matched {matches}")

    if "not" in schema:
        branch_issues = []
        validate_schema(value, schema["not"], current_path, instance_path, store, branch_issues)
        if not branch_issues:
            add_issue(issues, instance_path, "NOT", "value matches a forbidden schema")


def is_worker_role(role: str) -> bool:
    return role in WORKER_ROLES or role.startswith("worker:")


def actor_matches(role: str, allowed: Iterable[str]) -> bool:
    for item in allowed:
        if item == role:
            return True
        if item == "worker:*" and is_worker_role(role):
            return True
    return False


def load_q_map(path: Path) -> tuple[set[str], set[tuple[str, str]], set[tuple[str, str, str]]]:
    work_packages: set[str] = set()
    parents: set[tuple[str, str]] = set()
    subitems: set[tuple[str, str, str]] = set()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            required_columns = {"work_package", "q_parent", "q_subitem"}
            if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
                raise SchemaLoadError("q-map must have work_package, q_parent, q_subitem columns")
            for row in reader:
                work_package = (row.get("work_package") or "").strip()
                q_parent = (row.get("q_parent") or "").strip()
                q_subitem = (row.get("q_subitem") or "").strip()
                if not work_package or not q_parent:
                    continue
                work_packages.add(work_package)
                parents.add((work_package, q_parent))
                if q_subitem and q_subitem != "*":
                    subitems.add((work_package, q_parent, q_subitem))
    except (OSError, UnicodeDecodeError) as exc:
        raise SchemaLoadError(f"cannot read q-map: {exc}") from exc
    return work_packages, parents, subitems


def collect_registry_paths(directory: Path) -> list[Path]:
    """List registry files in a directory without swallowing permission errors.

    ``Path.glob`` hides enumeration failures (an unreadable directory yields an
    empty result), which would silently turn a broken registry into "no prior
    dispatch". ``os.scandir`` propagates the OSError so the caller can report
    a load failure instead of passing the check.
    """
    try:
        with os.scandir(directory) as entries:
            names = sorted(entry.name for entry in entries)
    except OSError as exc:
        raise SchemaLoadError(f"cannot read registry directory {directory}: {exc}") from exc
    return [directory / name for name in names if name.lower().endswith(REGISTRY_SUFFIXES)]


def load_handoff_registry(path: Path, *, require_success: bool = False) -> tuple[set[str], set[tuple[str, str, str, str]]]:
    """Load handoff registry (IDs and active dispatch keys).

    Args:
        path: Path to registry file or directory
        require_success: If True, raise SchemaLoadError on any error; otherwise skip unreadable files.
            Directory enumeration failures always raise, because an unreadable
            directory cannot be told apart from an empty one.

    Returns:
        tuple of (handoff_ids_set, active_dispatch_keys_set)
        where active_dispatch_keys are (from_role, to_role, work_package, parent_item)
        excluding CLOSED and CANCELLED entries.
    """
    if require_success and not path.exists():
        raise SchemaLoadError(f"registry path does not exist: {path}")

    all_ids: set[str] = set()
    active_keys: set[tuple[str, str, str, str]] = set()
    paths_to_process: list[Path] = []

    if path.is_file():
        paths_to_process.append(path)
    elif path.is_dir():
        paths_to_process.extend(collect_registry_paths(path))

    def validate_registry_item(item: Any, source_path: Path) -> None:
        """Validate a single registry item has correct types."""
        if not isinstance(item, dict):
            if require_success:
                raise SchemaLoadError(f"invalid registry item in {source_path}: expected object, got {type(item).__name__}")
            return

        # Validate handoff_id is a string if present
        if "handoff_id" in item:
            hid = item["handoff_id"]
            if not isinstance(hid, str):
                if require_success:
                    raise SchemaLoadError(f"invalid handoff_id in {source_path}: expected string, got {type(hid).__name__}")
                return
            all_ids.add(hid)

        # Collect active dispatch keys
        status = item.get("status", "")
        if not isinstance(status, str):
            if require_success:
                raise SchemaLoadError(
                    f"invalid status in {source_path}: expected string, got {type(status).__name__}"
                )
            return
        if (
            isinstance(item.get("from_role"), str)
            and isinstance(item.get("to_role"), str)
            and isinstance(item.get("work_package"), str)
            and isinstance(item.get("parent_item"), str)
            and status not in {"CLOSED", "CANCELLED"}
        ):
            key = (
                item["from_role"],
                item["to_role"],
                item["work_package"],
                item["parent_item"],
            )
            active_keys.add(key)

    for reg_path in paths_to_process:
        try:
            content = reg_path.read_text(encoding="utf-8").strip()
            if not content:
                continue
            if reg_path.suffix.lower() in JSONL_SUFFIXES:
                # JSONL: one JSON object per line
                for line in content.splitlines():
                    if line.strip():
                        try:
                            item = json.loads(line)
                        except json.JSONDecodeError as e:
                            if require_success:
                                raise SchemaLoadError(f"invalid JSON in {reg_path}: {e}")
                            continue
                        # Handle array shell in JSONL
                        if isinstance(item, list):
                            if len(item) == 1 and isinstance(item[0], dict):
                                validate_registry_item(item[0], reg_path)
                            elif require_success:
                                raise SchemaLoadError(f"invalid JSONL array in {reg_path}: expected object or single-element array")
                        else:
                            validate_registry_item(item, reg_path)
            else:
                # JSON: either single object or array of objects
                try:
                    obj = json.loads(content)
                except json.JSONDecodeError as e:
                    if require_success:
                        raise SchemaLoadError(f"invalid JSON in {reg_path}: {e}")
                    continue

                # Validate root type
                if obj is None:
                    if require_success:
                        raise SchemaLoadError(f"invalid JSON root in {reg_path}: null is not allowed")
                    continue
                elif not isinstance(obj, (dict, list)):
                    if require_success:
                        raise SchemaLoadError(f"invalid JSON root in {reg_path}: expected object or array, got {type(obj).__name__}")
                    continue

                if isinstance(obj, dict):
                    validate_registry_item(obj, reg_path)
                elif isinstance(obj, list):
                    for item in obj:
                        validate_registry_item(item, reg_path)
        except OSError as e:
            if require_success:
                raise SchemaLoadError(f"cannot read {reg_path}: {e}")
            continue
        except UnicodeDecodeError as e:
            if require_success:
                raise SchemaLoadError(f"cannot decode {reg_path} as UTF-8: {e}")
            continue

    return all_ids, active_keys


def validate_handoff(
    data: dict[str, Any],
    issues: list[dict[str, str]],
    q_map: tuple[set[str], set[tuple[str, str]], set[tuple[str, str, str]]] | None,
    registry: tuple[set[str], set[tuple[str, str, str, str]]] | None = None,
) -> None:
    from_role = data.get("from_role", "")
    to_role = data.get("to_role", "")
    authority = data.get("authority", {}) if isinstance(data.get("authority"), dict) else {}
    scope = authority.get("scope")
    allowed_actions = authority.get("allowed_actions", []) if isinstance(authority.get("allowed_actions"), list) else []
    forbidden = data.get("forbidden", []) if isinstance(data.get("forbidden"), list) else []

    if from_role == to_role:
        add_issue(issues, "$.to_role", "SELF_HANDOFF", "from_role and to_role must differ")

    if from_role == "issue_triage":
        if to_role != "research_manager":
            add_issue(issues, "$.to_role", "TRIAGE_ROUTE", "issue_triage may hand off only to research_manager")
    elif from_role == "mainline":
        if to_role != "research_manager":
            add_issue(issues, "$.to_role", "MAINLINE_ROUTE", "mainline may hand back only to research_manager")
    elif from_role == "research_manager":
        if to_role == "issue_triage":
            add_issue(issues, "$.to_role", "DISPATCH_ROUTE", "issue_triage is event-driven, not an assigned role")
    else:
        add_issue(
            issues,
            "$.from_role",
            "DISPATCHER_NOT_ALLOWED",
            "only research_manager, mainline, or issue_triage may issue a handoff",
        )

    reply_to = data.get("reply_to", {}) if isinstance(data.get("reply_to"), dict) else {}
    if reply_to.get("role") != from_role:
        add_issue(issues, "$.reply_to.role", "REPLY_ROUTE", "reply_to.role must equal from_role")

    work_package = data.get("work_package", "")
    q_refs = data.get("q_refs", []) if isinstance(data.get("q_refs"), list) else []
    if work_package == "N/A" and q_refs:
        add_issue(issues, "$.q_refs", "Q_REFS_WITHOUT_PACKAGE", "q_refs must be empty when work_package is N/A")

    if q_map is not None and work_package != "N/A":
        work_packages, parents, subitems = q_map
        if work_package not in work_packages:
            add_issue(issues, "$.work_package", "UNKNOWN_WORK_PACKAGE", f"{work_package!r} is not in q-map")
        for index, q_ref in enumerate(q_refs):
            if not isinstance(q_ref, str):
                continue
            if "-" in q_ref:
                q_parent, q_subitem = q_ref.split("-", 1)
                if (work_package, q_parent, q_subitem) not in subitems and (work_package, q_parent) not in parents:
                    add_issue(
                        issues,
                        join_index("$.q_refs", index),
                        "Q_REF_NOT_MAPPED",
                        f"{q_ref} is not mapped to {work_package}",
                    )
            else:
                if (work_package, q_ref) not in parents:
                    add_issue(
                        issues,
                        join_index("$.q_refs", index),
                        "Q_REF_NOT_MAPPED",
                        f"{q_ref} is not mapped to {work_package}",
                    )

    for index, forbidden_action in enumerate(forbidden):
        if isinstance(forbidden_action, str) and forbidden_action in allowed_actions:
            add_issue(
                issues,
                join_index("$.forbidden", index),
                "AUTHORITY_CONFLICT",
                f"{forbidden_action} is both forbidden and allowed",
            )

    for action in sorted(ALWAYS_FORBIDDEN - set(forbidden)):
        add_issue(
            issues,
            "$.forbidden",
            "FORBIDDEN_INCOMPLETE",
            f"universal prohibition {action} must be listed",
        )

    for index, action in enumerate(allowed_actions):
        action_path = join_index("$.authority.allowed_actions", index)
        if not isinstance(action, str):
            continue
        if action in NON_GRANTABLE_ACTIONS:
            add_issue(issues, action_path, "NON_GRANTABLE_ACTION", f"{action} cannot be granted")
        if action in OWNER_APPROVAL_ACTIONS and not authority.get("owner_approval_ref"):
            add_issue(
                issues,
                action_path,
                "OWNER_APPROVAL_REQUIRED",
                f"{action} requires authority.owner_approval_ref",
            )
        if action == "MODEL_OR_DRAWING" and to_role != "mainline":
            add_issue(issues, action_path, "MODEL_POLICY", "MODEL_OR_DRAWING may be granted only to mainline")
        if action == "WRITE_PRODUCT_LEDGER":
            if to_role != "mainline" or scope != "PRODUCT_WRITEBACK":
                add_issue(
                    issues,
                    action_path,
                    "LEDGER_POLICY",
                    "WRITE_PRODUCT_LEDGER requires mainline and PRODUCT_WRITEBACK",
                )
        if action == "DISPATCH_WORK":
            if to_role != "research_manager" or scope != "DISPATCH_ONLY":
                add_issue(
                    issues,
                    action_path,
                    "DISPATCH_POLICY",
                    "DISPATCH_WORK requires research_manager and DISPATCH_ONLY",
                )
        if action == "MERGE_PULL_REQUEST":
            if to_role != "pr_review" or scope != "GATE_AND_MERGE":
                add_issue(
                    issues,
                    action_path,
                    "MERGE_POLICY",
                    "MERGE_PULL_REQUEST requires pr_review and GATE_AND_MERGE",
                )

    if scope == "READ_ONLY":
        disallowed = set(allowed_actions) - READ_ONLY_ALLOWED
        for action in sorted(disallowed):
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "READ_ONLY_SCOPE",
                f"{action} is not allowed under READ_ONLY",
            )
    elif scope == "EDIT_IN_SCOPE":
        for action in sorted(set(allowed_actions) & {"MERGE_PULL_REQUEST", "WRITE_PRODUCT_LEDGER", "DISPATCH_WORK"}):
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "EDIT_SCOPE",
                f"{action} is not allowed under EDIT_IN_SCOPE",
            )
    elif scope == "DISPATCH_ONLY":
        if to_role != "research_manager":
            add_issue(issues, "$.to_role", "DISPATCH_SCOPE", "DISPATCH_ONLY handoff must target research_manager")
        if "DISPATCH_WORK" not in allowed_actions:
            add_issue(issues, "$.authority.allowed_actions", "DISPATCH_SCOPE", "DISPATCH_ONLY must allow DISPATCH_WORK")
        for action in sorted(set(allowed_actions) - {"READ_REPO", "ANALYZE", "RUN_LOCAL_CHECKS", "DISPATCH_WORK"}):
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "DISPATCH_SCOPE",
                f"{action} is not allowed under DISPATCH_ONLY",
            )
    elif scope == "GATE_AND_MERGE":
        if to_role != "pr_review":
            add_issue(issues, "$.to_role", "GATE_SCOPE", "GATE_AND_MERGE handoff must target pr_review")
        if "MERGE_PULL_REQUEST" not in allowed_actions:
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "GATE_SCOPE",
                "GATE_AND_MERGE must allow MERGE_PULL_REQUEST",
            )
        for action in sorted(
            set(allowed_actions)
            - {
                "READ_REPO",
                "ANALYZE",
                "RUN_LOCAL_CHECKS",
                "WRITE_ARTIFACTS",
                "MERGE_PULL_REQUEST",
            }
        ):
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "GATE_SCOPE",
                f"{action} is not allowed under GATE_AND_MERGE",
            )
    elif scope == "PRODUCT_WRITEBACK":
        if to_role != "mainline":
            add_issue(issues, "$.to_role", "WRITEBACK_SCOPE", "PRODUCT_WRITEBACK handoff must target mainline")
        if "WRITE_PRODUCT_LEDGER" not in allowed_actions:
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "WRITEBACK_SCOPE",
                "PRODUCT_WRITEBACK must allow WRITE_PRODUCT_LEDGER",
            )
        for action in sorted(
            set(allowed_actions)
            - {"READ_REPO", "ANALYZE", "RUN_LOCAL_CHECKS", "WRITE_ARTIFACTS", "WRITE_PRODUCT_LEDGER"}
        ):
            add_issue(
                issues,
                "$.authority.allowed_actions",
                "WRITEBACK_SCOPE",
                f"{action} is not allowed under PRODUCT_WRITEBACK",
            )

    if to_role == "pr_review" and scope != "GATE_AND_MERGE":
        add_issue(issues, "$.authority.scope", "PR_REVIEW_SCOPE", "to_role pr_review requires GATE_AND_MERGE")
    if to_role == "review_worker" and scope != "READ_ONLY":
        add_issue(issues, "$.authority.scope", "REVIEWER_SCOPE", "review_worker must be READ_ONLY")
    if to_role in {"research_worker", "engineering_worker"} and scope not in {"READ_ONLY", "EDIT_IN_SCOPE"}:
        add_issue(issues, "$.authority.scope", "WORKER_SCOPE", "worker roles require READ_ONLY or EDIT_IN_SCOPE")
    if to_role in {"general_architecture", "design_trace"} and scope not in {"READ_ONLY", "EDIT_IN_SCOPE"}:
        add_issue(issues, "$.authority.scope", "SPECIALIST_SCOPE", "specialist role requires READ_ONLY or EDIT_IN_SCOPE")

    acceptance = data.get("acceptance", []) if isinstance(data.get("acceptance"), list) else []
    seen_ids: set[str] = set()
    for index, item in enumerate(acceptance):
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if isinstance(item_id, str):
            if item_id in seen_ids:
                add_issue(issues, join_index("$.acceptance", index) + ".id", "DUPLICATE_ACCEPTANCE_ID", "id must be unique")
            seen_ids.add(item_id)

    # Check registry for duplicate handoff_id or active dispatch
    handoff_id = data.get("handoff_id")
    if registry is not None and isinstance(handoff_id, str) and handoff_id:
        registered_ids, active_dispatches = registry
        if handoff_id in registered_ids:
            add_issue(issues, "$.handoff_id", "DUPLICATE_HANDOFF_ID", f"handoff_id {handoff_id!r} already exists in registry")
        # Check for duplicate dispatch (same from_role, to_role, work_package, parent_item)
        from_role = data.get("from_role", "")
        to_role = data.get("to_role", "")
        work_package = data.get("work_package", "")
        parent_item = data.get("parent_item", "")
        dispatch_key = (from_role, to_role, work_package, parent_item)
        if dispatch_key in active_dispatches:
            add_issue(issues, "$.handoff_id", "DUPLICATE_DISPATCH", "an active handoff for the same sender, recipient, work package, and parent item exists")


def validate_receipt(data: dict[str, Any], issues: list[dict[str, str]]) -> None:
    from_role = data.get("from_role", "")
    to_role = data.get("to_role", "")
    status = data.get("status")
    review_status = data.get("review_status")
    reviewer_role = data.get("reviewer_role")
    artifacts = data.get("artifacts", []) if isinstance(data.get("artifacts"), list) else []
    verification = data.get("verification", []) if isinstance(data.get("verification"), list) else []
    counterexamples = data.get("counterexamples", []) if isinstance(data.get("counterexamples"), list) else []
    limitations = data.get("limitations", []) if isinstance(data.get("limitations"), list) else []
    needs = data.get("needs", []) if isinstance(data.get("needs"), list) else []

    if from_role == to_role:
        add_issue(issues, "$.to_role", "SELF_RECEIPT", "from_role and to_role must differ")
    if to_role not in COORDINATOR_ROLES:
        add_issue(issues, "$.to_role", "RECEIPT_ROUTE", "receipt must return to research_manager or mainline")
    if from_role in {"issue_triage", "pr_review"} and to_role == "mainline":
        add_issue(issues, "$.to_role", "RECEIPT_ROUTE", "this role must return to research_manager")

    if review_status in {"INDEPENDENT_PASSED", "INDEPENDENT_RETURNED"}:
        if not isinstance(reviewer_role, str) or not reviewer_role:
            add_issue(issues, "$.reviewer_role", "REVIEWER_REQUIRED", "independent review requires reviewer_role")
        elif reviewer_role == from_role:
            add_issue(issues, "$.reviewer_role", "SELF_REVIEW_NOT_INDEPENDENT", "reviewer_role must differ from from_role")
    if review_status == "SELF_REVIEWED" and reviewer_role is not None and reviewer_role != from_role:
        add_issue(issues, "$.reviewer_role", "SELF_REVIEW_MISMATCH", "self review must name from_role")

    if status == "DELIVERED":
        if not artifacts:
            add_issue(issues, "$.artifacts", "DELIVERY_EVIDENCE", "DELIVERED requires at least one hashed artifact")
        if not verification:
            add_issue(issues, "$.verification", "DELIVERY_VERIFICATION", "DELIVERED requires at least one command result")
        elif not any(
            isinstance(item, dict) and item.get("result") == "PASS" and item.get("exit_code") == 0
            for item in verification
        ):
            add_issue(
                issues,
                "$.verification",
                "DELIVERY_VERIFICATION",
                "DELIVERED requires at least one PASS with exit_code 0",
            )
        if not counterexamples:
            add_issue(issues, "$.counterexamples", "DELIVERY_COUNTEREXAMPLE", "DELIVERED requires a tested counterexample")
        for index, item in enumerate(counterexamples):
            if isinstance(item, dict) and item.get("status") != "PASS":
                add_issue(
                    issues,
                    join_index("$.counterexamples", index) + ".status",
                    "DELIVERY_COUNTEREXAMPLE",
                    "DELIVERED requires every counterexample status to be PASS",
                )
        if not data.get("base_commit") and not data.get("source_pin"):
            add_issue(issues, "$.base_commit", "DELIVERY_VERSION_PIN", "DELIVERED requires base_commit or source_pin")
        if data.get("next_action") not in {"AWAIT_INDEPENDENT_REVIEW", "RETURN_TO_DISPATCHER"}:
            add_issue(
                issues,
                "$.next_action",
                "DELIVERY_NEXT_ACTION",
                "DELIVERED must await independent review or return to dispatcher",
            )
        if review_status in {"INDEPENDENT_RETURNED", "BLOCKED"}:
            add_issue(issues, "$.review_status", "DELIVERY_REVIEW_CONFLICT", "returned or blocked review cannot be DELIVERED")

    elif status in {"PARTIAL", "BLOCKED", "REJECTED"}:
        if not needs:
            add_issue(issues, "$.needs", "NON_DELIVERY_NEEDS", f"{status} requires explicit needs")
        if not limitations:
            add_issue(issues, "$.limitations", "NON_DELIVERY_LIMITS", f"{status} requires explicit limitations")
        if status == "BLOCKED" and data.get("next_action") not in {
            "REPLAN",
            "UNBLOCK_REQUIRED",
            "ESCALATE_OWNER",
            "RETURN_TO_DISPATCHER",
        }:
            add_issue(issues, "$.next_action", "BLOCKED_NEXT_ACTION", "BLOCKED must name a recovery next_action")


def load_state_machines() -> dict[str, Any]:
    path = SCHEMA_DIR / "state-machines.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SchemaLoadError(f"cannot load state-machines.json: {exc}") from exc


def validate_state_transition(data: dict[str, Any], issues: list[dict[str, str]]) -> None:
    config = load_state_machines()
    machines = config.get("machines", {}) if isinstance(config, dict) else {}
    entity_type = data.get("entity_type")
    machine = machines.get(entity_type) if isinstance(machines, dict) else None
    if not isinstance(machine, dict):
        add_issue(issues, "$.entity_type", "UNKNOWN_ENTITY_TYPE", "entity_type has no state machine")
        return

    from_state = data.get("from_state", "")
    to_state = data.get("to_state", "")
    states = set(machine.get("states", []))
    transitions = machine.get("transitions", {})
    if from_state not in states:
        add_issue(issues, "$.from_state", "UNKNOWN_STATE", f"unknown state {from_state!r}")
    if to_state not in states:
        add_issue(issues, "$.to_state", "UNKNOWN_STATE", f"unknown state {to_state!r}")
    if from_state == to_state:
        add_issue(issues, "$.to_state", "NOOP_TRANSITION", "from_state and to_state must differ")
    allowed_targets = transitions.get(from_state, []) if isinstance(transitions, dict) else []
    if from_state in states and to_state in states and to_state not in allowed_targets:
        add_issue(
            issues,
            "$.to_state",
            "ILLEGAL_TRANSITION",
            f"{entity_type}: {from_state} -> {to_state} is not allowed",
        )

    prev_version = data.get("prev_version")
    new_version = data.get("new_version")
    if isinstance(prev_version, int) and isinstance(new_version, int) and new_version != prev_version + 1:
        add_issue(issues, "$.new_version", "VERSION_GAP", "new_version must equal prev_version + 1")

    gate_result = data.get("gate_result", {}) if isinstance(data.get("gate_result"), dict) else {}
    gate_status = gate_result.get("status")
    checks = gate_result.get("checks", []) if isinstance(gate_result.get("checks"), list) else []
    if gate_status == "PASSED":
        if not checks:
            add_issue(issues, "$.gate_result.checks", "GATE_CHECKS_REQUIRED", "PASSED gate needs at least one check")
        for index, check in enumerate(checks):
            if isinstance(check, dict) and check.get("status") != "PASSED":
                add_issue(
                    issues,
                    join_index("$.gate_result.checks", index) + ".status",
                    "GATE_CHECK_INCONSISTENT",
                    "PASSED gate requires every check to be PASSED",
                )
    gate_required = machine.get("gate_required_to", {})
    if to_state in gate_required and gate_status not in gate_required[to_state]:
        add_issue(
            issues,
            "$.gate_result.status",
            "GATE_REQUIRED",
            f"{entity_type}: transition to {to_state} requires gate status {gate_required[to_state]}",
        )
    rollback_targets = set(machine.get("rollback_targets", [])) | {"CANCELLED"}
    if gate_status in {"FAILED", "UNKNOWN"} and to_state not in rollback_targets:
        add_issue(
            issues,
            "$.to_state",
            "GATE_FAILED_CANNOT_ADVANCE",
            f"failed or unknown gate cannot advance to {to_state}",
        )

    allowed_actors = machine.get("allowed_actors", {})
    if isinstance(allowed_actors, dict) and to_state in allowed_actors:
        if not actor_matches(data.get("actor_role", ""), allowed_actors[to_state]):
            add_issue(
                issues,
                "$.actor_role",
                "ACTOR_NOT_ALLOWED",
                f"{data.get('actor_role')!r} may not move {entity_type} to {to_state}",
            )


def validate_pr_gate(data: dict[str, Any], issues: list[dict[str, str]]) -> None:
    target = data.get("target", {}) if isinstance(data.get("target"), dict) else {}
    findings = data.get("findings", []) if isinstance(data.get("findings"), list) else []
    blocking = [f for f in findings if isinstance(f, dict) and f.get("severity") == "BLOCKING"]
    conclusion = data.get("conclusion")
    action = data.get("action")

    if conclusion == "MERGEABLE" and blocking:
        add_issue(issues, "$.findings", "CONCLUSION_CONFLICT", "MERGEABLE cannot include BLOCKING findings")
    if conclusion != "MERGEABLE" and not blocking:
        add_issue(
            issues,
            "$.findings",
            "CONCLUSION_CONFLICT",
            "CHANGES_REQUIRED/BLOCKED requires at least one BLOCKING finding",
        )

    if action == "MERGE":
        gate_failures: list[tuple[str, str, str]] = []
        if data.get("reviewer_role") != "pr_review":
            gate_failures.append(("$.reviewer_role", "REVIEWER_NOT_PR_REVIEW", "only pr_review may approve a merge"))
        if data.get("actor_role") != "pr_review":
            gate_failures.append(("$.actor_role", "MERGE_ACTOR_NOT_PR_REVIEW", "only pr_review may merge"))
        if data.get("reviewer_role") == data.get("author_role"):
            gate_failures.append(("$.reviewer_role", "SELF_REVIEW_NOT_INDEPENDENT", "reviewer_role must differ from author_role"))
        if conclusion != "MERGEABLE":
            gate_failures.append(("$.conclusion", "MERGE_GATE_CONCLUSION", "merge requires conclusion MERGEABLE"))
        if blocking:
            gate_failures.append(("$.findings", "MERGE_GATE_FINDINGS", "merge requires no BLOCKING findings"))
        if data.get("ci_status") != "PASSED":
            gate_failures.append(("$.ci_status", "MERGE_GATE_CI", "merge requires CI PASSED, not failed/pending/absent"))
        if data.get("mergeable") is not True:
            gate_failures.append(("$.mergeable", "MERGE_GATE_CONFLICT", "merge requires mergeable=true"))
        if data.get("is_draft") is not False:
            gate_failures.append(("$.is_draft", "MERGE_GATE_DRAFT", "merge requires is_draft=false"))
        if data.get("unresolved_blocking_threads") != 0:
            gate_failures.append(
                (
                    "$.unresolved_blocking_threads",
                    "MERGE_GATE_THREADS",
                    "merge requires zero unresolved blocking threads",
                )
            )
        if target.get("pr_state") != "OPEN":
            gate_failures.append(("$.target.pr_state", "MERGE_GATE_STATE", "merge requires PR state OPEN"))
        reviewed = target.get("reviewed_head_sha")
        observed = target.get("observed_head_sha")
        if not isinstance(observed, str) or observed != reviewed:
            gate_failures.append(
                (
                    "$.target.observed_head_sha",
                    "MERGE_GATE_HEAD",
                    "merge requires observed_head_sha to equal reviewed_head_sha",
                )
            )
        if data.get("merge_method") != "SQUASH":
            gate_failures.append(("$.merge_method", "MERGE_METHOD", "merge requires SQUASH"))
        if data.get("post_action_state") != "MERGED":
            gate_failures.append(("$.post_action_state", "MERGE_READBACK", "after merge, post_action_state must be MERGED"))
        for path, code, message in gate_failures:
            add_issue(issues, path, code, message)
    elif action == "REPORT_ONLY":
        if data.get("merge_method") != "NONE":
            add_issue(issues, "$.merge_method", "REPORT_ONLY_METHOD", "REPORT_ONLY requires merge_method NONE")


def validate_team(data: dict[str, Any], issues: list[dict[str, str]]) -> None:
    roles = data.get("roles", []) if isinstance(data.get("roles"), list) else []
    candidates = data.get("candidates", []) if isinstance(data.get("candidates"), list) else []
    if not roles and not candidates:
        add_issue(issues, "$.roles", "TEAM_EMPTY", "a team needs at least one role or candidate")

    role_names: set[str] = set()
    for index, role in enumerate(roles):
        if not isinstance(role, dict):
            continue
        name = role.get("name", "")
        key = name.lower() if isinstance(name, str) else ""
        if key in role_names:
            add_issue(issues, join_index("$.roles", index) + ".name", "DUPLICATE_ROLE_NAME", f"duplicate role name {name!r}")
        role_names.add(key)
        if "folders" not in role or not isinstance(role.get("folders"), list):
            add_issue(
                issues,
                join_index("$.roles", index) + ".folders",
                "ROLE_FOLDERS_REQUIRED",
                "fixed roles must declare folders (empty list for read-only roles)",
            )
        instructions = role.get("instructions")
        if not isinstance(instructions, str) or not instructions.strip():
            add_issue(
                issues,
                join_index("$.roles", index) + ".instructions",
                "ROLE_INSTRUCTIONS_REQUIRED",
                "fixed roles must have non-empty instructions",
            )

    candidate_names: set[str] = set()
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            continue
        name = candidate.get("name", "")
        key = name.lower() if isinstance(name, str) else ""
        if key in candidate_names:
            add_issue(
                issues,
                join_index("$.candidates", index) + ".name",
                "DUPLICATE_CANDIDATE_NAME",
                f"duplicate candidate name {name!r}",
            )
        if key in role_names:
            add_issue(
                issues,
                join_index("$.candidates", index) + ".name",
                "CANDIDATE_IS_ROLE",
                f"candidate {name!r} has the same name as a role",
            )
        candidate_names.add(key)
        notes = candidate.get("notes")
        if not isinstance(notes, str) or not notes.strip():
            add_issue(
                issues,
                join_index("$.candidates", index) + ".notes",
                "CANDIDATE_NOTES_REQUIRED",
                "candidate must describe what it is good at and must not be given",
            )

    if data.get("mode") == "none" and (roles or candidates):
        add_issue(issues, "$.mode", "MODE_NONE_WITH_MEMBERS", "mode none cannot start member roles")


def detect_kind(data: Any) -> str | None:
    if isinstance(data, dict):
        contract_type = data.get("contract_type")
        if contract_type == "review_decision":
            return "pr_gate"
        if contract_type in SCHEMA_FILES:
            return contract_type
        if data.get("version") == 1 and "lead" in data and "roles" in data:
            return "team"
    return None


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SchemaLoadError(f"cannot read input: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise SchemaLoadError(f"cannot decode input as UTF-8: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SchemaLoadError(f"invalid JSON: {exc}") from exc


def validate_file(
    kind: str,
    path: Path,
    *,
    strict_legacy: bool = False,
    q_map_path: Path | None = None,
    registry_path: Path | None = None,
) -> tuple[str, str, list[dict[str, str]]]:
    normalized_kind = KIND_ALIASES[kind]
    if normalized_kind != "team" and path.suffix.lower() in {".md", ".markdown", ".txt"}:
        if not path.exists():
            raise SchemaLoadError(f"input does not exist: {path}")
        if strict_legacy:
            return (
                normalized_kind,
                "INVALID",
                [{"path": "$", "code": "LEGACY_STRICT_MODE", "message": "legacy prose is rejected under --strict-legacy"}],
            )
        return normalized_kind, "LEGACY_READ_ONLY", []

    data = read_json(path)
    if normalized_kind == "auto":
        detected = detect_kind(data)
        if detected is None:
            if isinstance(data, dict) and "schema_version" not in data:
                if strict_legacy:
                    return "auto", "INVALID", [
                        {"path": "$", "code": "LEGACY_STRICT_MODE", "message": "unstructured legacy JSON is rejected under --strict-legacy"}
                    ]
                return "auto", "LEGACY_READ_ONLY", []
            raise SchemaLoadError("cannot infer contract_type from input")
        normalized_kind = detected
    elif isinstance(data, dict) and "schema_version" not in data and normalized_kind != "team":
        if strict_legacy:
            return normalized_kind, "INVALID", [
                {"path": "$", "code": "LEGACY_STRICT_MODE", "message": "legacy JSON without schema_version is rejected under --strict-legacy"}
            ]
        return normalized_kind, "LEGACY_READ_ONLY", []

    # Normalize old name to pr_gate in memory for validation
    if normalized_kind == "pr_gate" and isinstance(data, dict) and data.get("contract_type") == "review_decision":
        data = {**data, "contract_type": "pr_gate"}

    schema_path = SCHEMA_DIR / SCHEMA_FILES[normalized_kind]
    store = SchemaStore(SCHEMA_DIR)
    schema = store.load(schema_path)
    issues: list[dict[str, str]] = []
    validate_schema(data, schema, schema_path, "$", store, issues)
    if not issues:
        assert isinstance(data, dict)
        if normalized_kind == "handoff":
            q_map = load_q_map(q_map_path) if q_map_path else None
            registry = load_handoff_registry(registry_path, require_success=bool(registry_path)) if registry_path else None
            validate_handoff(data, issues, q_map, registry)
        elif normalized_kind == "receipt":
            validate_receipt(data, issues)
        elif normalized_kind == "state_transition":
            validate_state_transition(data, issues)
        elif normalized_kind == "pr_gate":
            validate_pr_gate(data, issues)
        elif normalized_kind == "team":
            validate_team(data, issues)
    return normalized_kind, ("INVALID" if issues else "OK"), issues


def print_result(kind: str, display_path: str, status: str, issues: list[dict[str, str]], as_json: bool) -> None:
    if as_json:
        print(
            json.dumps(
                {
                    "status": status,
                    "kind": kind,
                    "file": display_path,
                    "error_count": len(issues),
                    "errors": issues,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    print(f"{status} kind={kind} file={display_path}")
    for issue in issues:
        print(f"  - {issue['path']}: [{issue['code']}] {issue['message']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate collaboration contract JSON and legacy prose.")
    parser.add_argument(
        "--kind",
        "-k",
        choices=sorted(KIND_ALIASES),
        default="auto",
        help="contract kind; auto detects contract_type or Ensemble team",
    )
    parser.add_argument("path", nargs="?", help="file to validate")
    parser.add_argument("--json", action="store_true", help="emit JSON result")
    parser.add_argument("--strict-legacy", action="store_true", help="reject legacy prose/unstructured records")
    parser.add_argument("--q-map", type=Path, help="optional TSV work-package/Q bridge map for handoff checks")
    parser.add_argument("--registry", type=Path, help="read-only prior handoff registry for duplicate detection")
    parser.add_argument("--list-kinds", action="store_true", help="print supported schema kinds")
    args = parser.parse_args(argv)

    if args.list_kinds:
        print(" ".join(sorted(SCHEMA_FILES)))
        return 0
    if not args.path:
        parser.error("path is required unless --list-kinds is used")

    path = Path(args.path)
    try:
        kind, status, issues = validate_file(
            args.kind,
            path,
            strict_legacy=args.strict_legacy,
            q_map_path=args.q_map,
            registry_path=args.registry,
        )
    except SchemaLoadError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2

    print_result(kind, args.path, status, issues, args.json)
    if status in {"OK", "LEGACY_READ_ONLY"}:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
