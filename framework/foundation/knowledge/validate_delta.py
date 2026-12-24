#!/usr/bin/env python3
"""Read-only validation for a task-scoped knowledge delta."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import knowledge_schema as ks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delta")
    parser.add_argument("--root", required=True, help="evidence root directory")
    parser.add_argument("--policy")
    parser.add_argument("--allow-synthetic", action="store_true")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        delta = ks.load_json(args.delta)
        policy = ks.load_policy(args.policy)
    except ValueError as exc:
        print(f"INPUT_ERROR {exc}", file=sys.stderr)
        return 2
    try:
        errors, warnings = ks.validate_delta(
            delta, args.root, policy=policy, allow_synthetic=args.allow_synthetic
        )
        info = ks.summary(delta)
    except OSError as exc:
        errors = [f"EVIDENCE_IO_ERROR {type(exc).__name__}: {exc}"]
        warnings = []
        info = {"items": 0, "layers": {}, "evidence_statuses": {}}
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        errors = [f"UNEXPECTED_STRUCTURE {type(exc).__name__}: {exc}"]
        warnings = []
        info = {"items": 0, "layers": {}, "evidence_statuses": {}}
    lines = [
        f"DELTA {delta.get('delta_id') if isinstance(delta, dict) else '?'}",
        f"ITEMS {info['items']}",
        "LAYERS " + " ".join(f"{key}={value}" for key, value in info["layers"].items()),
        "EVIDENCE_STATUSES " + " ".join(f"{key}={value}" for key, value in info["evidence_statuses"].items()),
    ]
    lines.extend("WARN " + item for item in warnings)
    lines.extend("ERROR " + item for item in errors)
    lines.append(f"RESULT {'FAIL' if errors else 'OK'} errors={len(errors)} warnings={len(warnings)}")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if args.out:
        try:
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
        except OSError as exc:
            print(f"OUTPUT_ERROR {args.out}: {exc}", file=sys.stderr)
            return 2
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
