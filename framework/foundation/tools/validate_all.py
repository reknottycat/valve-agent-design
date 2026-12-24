"""Run structure, identity, configuration and semantics checks."""
import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from foundation_schema import load_json, validate_structure
import validate_configuration
import validate_identity
import validate_semantics


def run(graph, root):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph")
    parser.add_argument("--root", default=".", help="evidence root directory; default current directory")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        graph = load_json(args.graph)
    except ValueError as exc:
        print(f"INPUT_ERROR {exc}", file=sys.stderr)
        return 2
    errors, warnings = run(graph, args.root)
    kinds = Counter(node.get("kind") for node in graph.get("nodes", []) if isinstance(node, dict))
    statuses = Counter(node.get("status") for node in graph.get("nodes", []) if isinstance(node, dict))
    lines = [
        f"GRAPH {args.graph}",
        f"REVISION {graph.get('revision')}",
        f"NODES {len(graph.get('nodes', []))}",
        "KINDS " + " ".join(f"{k}={v}" for k, v in sorted(kinds.items())),
        "STATUSES " + " ".join(f"{k}={v}" for k, v in sorted(statuses.items())),
    ]
    lines.extend("WARN " + item for item in warnings)
    lines.extend("ERROR " + item for item in errors)
    lines.append(f"RESULT {'FAIL' if errors else 'OK'} errors={len(errors)} warnings={len(warnings)}")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
