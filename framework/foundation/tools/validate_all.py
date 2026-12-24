"""Run structure, identity, configuration and semantics checks."""
import argparse
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_schema import SCHEMA_ID, load_json, validate_structure
import validate_configuration
import validate_identity
import validate_semantics

V1_SCHEMA_ID = "configuration-graph/v1"
V1_ENVELOPE_FIELDS = frozenset(("version", "revision", "nodes"))
V1_TEXT = re.compile(r"^[^\s\x00-\x1f\x7f](?:[^\x00-\x1f\x7f]*[^\s\x00-\x1f\x7f])?$")


def _same_file(left, right):
    left = Path(left)
    right = Path(right)
    try:
        if left.resolve() == right.resolve():
            return True
    except (OSError, RuntimeError):
        pass
    try:
        return os.path.samefile(left, right)
    except OSError:
        return False


def _open_report(input_path, output_path):
    """Prepare --out without truncation and confirm it is distinct from the input."""
    try:
        input_stat = os.stat(input_path)
    except OSError as exc:
        raise ValueError(f"cannot inspect input graph: {exc}") from exc
    output_path = Path(output_path)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"--out parent cannot be created: {exc}") from exc
    if _same_file(input_path, output_path):
        raise ValueError("--out must not refer to the input graph")
    try:
        fd = os.open(output_path, os.O_WRONLY | os.O_CREAT, 0o666)
    except OSError as exc:
        raise ValueError(f"--out cannot be opened safely: {exc}") from exc
    try:
        output_stat = os.fstat(fd)
    except OSError as exc:
        os.close(fd)
        raise ValueError(f"--out identity cannot be verified: {exc}") from exc
    if (output_stat.st_dev, output_stat.st_ino) == (input_stat.st_dev, input_stat.st_ino):
        os.close(fd)
        raise ValueError("--out must not refer to the input graph")
    return fd


def classify_envelope(graph):
    """Classify the top-level envelope without migrating or rewriting the graph."""
    if not isinstance(graph, dict):
        return None, ["UNSUPPORTED_SCHEMA_VERSION: top-level JSON value must be an object"]
    if "version" in graph and "schema" in graph:
        return None, [
            "UNSUPPORTED_SCHEMA_VERSION: conflicting envelope "
            f"(version={graph['version']!r}, schema={graph['schema']!r})"
        ]
    if "version" in graph:
        version = graph["version"]
        if type(version) is not int or version != 1:
            return None, [f"UNSUPPORTED_SCHEMA_VERSION: version={version!r}"]
        fields = set(graph)
        missing = sorted(V1_ENVELOPE_FIELDS - fields)
        extra = sorted(fields - V1_ENVELOPE_FIELDS)
        if missing or extra:
            details = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if extra:
                details.append("unexpected " + ", ".join(extra))
            return None, [
                "UNSUPPORTED_SCHEMA_VERSION: invalid v1 envelope (" + "; ".join(details) + ")"
            ]
        if not isinstance(graph["revision"], str) or not V1_TEXT.fullmatch(graph["revision"]):
            return None, [
                "UNSUPPORTED_SCHEMA_VERSION: invalid v1 envelope "
                "(revision must satisfy the v1 text rule)"
            ]
        if not isinstance(graph["nodes"], list) or not graph["nodes"]:
            return None, [
                "UNSUPPORTED_SCHEMA_VERSION: invalid v1 envelope "
                "(nodes must be a non-empty list)"
            ]
        return V1_SCHEMA_ID, []
    if "schema" in graph:
        schema = graph["schema"]
        if schema != SCHEMA_ID:
            return None, [f"UNSUPPORTED_SCHEMA_VERSION: schema={schema!r}"]
        return SCHEMA_ID, []
    return None, [
        "UNSUPPORTED_SCHEMA_VERSION: missing envelope "
        f"(expected schema={SCHEMA_ID!r} or version=1)"
    ]


def run(graph, root):
    """Run rd-foundation checks on a graph already classified as rd-foundation/0.1."""
    errors = list(validate_structure(graph))
    warnings = []
    if errors:
        return errors, warnings
    for module in (validate_identity, validate_configuration, validate_semantics):
        if module is validate_identity:
            errs, warns = module.check(graph, root)
        else:
            errs, warns = module.check(graph)
        errors.extend(errs)
        warnings.extend(warns)
    return errors, list(dict.fromkeys(warnings))


def dispatch(graph, root):
    """Dispatch by top-level envelope; never migrate, rewrite or validate v1 as rd-foundation."""
    schema, errors = classify_envelope(graph)
    if errors:
        return {
            "schema": None,
            "applicability": "UNSUPPORTED",
            "errors": errors,
            "warnings": [],
            "reason": "",
            "exit_code": 1,
        }
    if schema == V1_SCHEMA_ID:
        return {
            "schema": schema,
            "applicability": "NOT_APPLICABLE",
            "errors": [],
            "warnings": [],
            "reason": (
                f"{V1_SCHEMA_ID} is outside SUPPORTED_SCHEMA ({SCHEMA_ID}) scope; "
                "rd-foundation validators were not run"
            ),
            "exit_code": 0,
        }
    errors, warnings = run(graph, root)
    return {
        "schema": schema,
        "applicability": "APPLICABLE",
        "errors": errors,
        "warnings": warnings,
        "reason": "",
        "exit_code": 1 if errors else 0,
    }


def _summary(graph, result):
    lines = [
        f"SCHEMA {result['schema'] or 'UNSUPPORTED'}",
        f"SUPPORTED_SCHEMA {SCHEMA_ID}",
        f"APPLICABILITY {result['applicability']}",
    ]
    if result["reason"]:
        lines.append("REASON " + result["reason"])
    if result["schema"] == V1_SCHEMA_ID:
        lines.extend([
            f"REVISION {graph['revision']}",
            f"NODES {len(graph['nodes'])}",
        ])
    elif result["schema"] == SCHEMA_ID:
        nodes = graph.get("nodes", [])
        if not isinstance(nodes, list):
            nodes = []
        kinds = Counter(
            node.get("kind")
            for node in nodes
            if isinstance(node, dict) and isinstance(node.get("kind"), str)
        )
        statuses = Counter(
            node.get("status")
            for node in nodes
            if isinstance(node, dict) and isinstance(node.get("status"), str)
        )
        lines.extend([
            f"REVISION {graph.get('revision')}",
            f"NODES {len(nodes)}",
            "KINDS " + " ".join(f"{k}={v}" for k, v in sorted(kinds.items())),
            "STATUSES " + " ".join(f"{k}={v}" for k, v in sorted(statuses.items())),
        ])
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph")
    parser.add_argument("--root", default=".", help="evidence root directory; default current directory")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    if args.out is not None and _same_file(args.graph, args.out):
        print("INPUT_ERROR --out must not refer to the input graph", file=sys.stderr)
        return 2
    try:
        graph = load_json(args.graph)
    except ValueError as exc:
        print(f"INPUT_ERROR {exc}", file=sys.stderr)
        return 2
    result = dispatch(graph, args.root)
    errors = result["errors"]
    warnings = result["warnings"]
    lines = [f"GRAPH {args.graph}", *_summary(graph, result)]
    lines.extend("WARN " + item for item in warnings)
    lines.extend("ERROR " + item for item in errors)
    if errors:
        outcome = "FAIL"
    elif result["applicability"] == "APPLICABLE":
        outcome = "OK"
    else:
        outcome = "NOT_APPLICABLE"
    lines.append(f"RESULT {outcome} errors={len(errors)} warnings={len(warnings)}")
    text = "\n".join(lines) + "\n"
    report_fd = None
    if args.out is not None:
        try:
            report_fd = _open_report(args.graph, args.out)
        except (OSError, ValueError) as exc:
            print(f"INPUT_ERROR {exc}", file=sys.stderr)
            return 2
    if report_fd is not None:
        try:
            os.ftruncate(report_fd, 0)
            os.lseek(report_fd, 0, os.SEEK_SET)
            payload = text.encode("utf-8")
            while payload:
                written = os.write(report_fd, payload)
                if written <= 0:
                    raise OSError("short write")
                payload = payload[written:]
        except OSError as exc:
            print(f"INPUT_ERROR --out write failed: {exc}", file=sys.stderr)
            return 2
        finally:
            os.close(report_fd)
    print(text, end="")
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
