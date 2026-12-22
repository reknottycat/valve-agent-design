"""Offline arithmetic for already comparable trials. No solver or release authority."""

import argparse
from decimal import Decimal, DecimalException, Inexact, localcontext


def amount(text):
    value = Decimal(text)
    if not value.is_finite() or value < 0:
        raise ValueError(f"expected a finite nonnegative measurement, got {text!r}")
    return value


def compare(args):
    if args.jobs < 1:
        raise ValueError("jobs must be positive")
    uncertainty = amount(args.uncertainty_s)
    totals = []
    for setup, wall in zip(args.setup_s, args.wall_s):
        seconds = amount(wall)
        if not seconds:
            raise ValueError("wall time must be positive")
        totals.append(amount(setup) + args.jobs * seconds)

    seen, failures = set(), []
    for name, measured, relation, limit in args.error:
        key = name.strip()
        if not key or key in seen:
            raise ValueError(f"empty or duplicate metric {name!r}")
        seen.add(key)
        if relation not in {"lt", "le"}:
            raise ValueError(f"{key}: specify lt (strict) or le (inclusive)")
        error, maximum = amount(measured), amount(limit)
        if error > maximum or (relation == "lt" and error == maximum):
            failures.append(key)
    if failures:
        return "OVER_LIMIT", ", ".join(failures)

    saved = totals[0] - totals[1]
    detail = f"baseline_s={totals[0]} candidate_s={totals[1]} saved_s={saved}"
    if abs(saved) <= uncertainty:
        return "UNRESOLVED", detail
    if saved < 0:
        return "SLOWER", detail
    return "FASTER_REVIEW", detail


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option, help_text in (
        ("--setup-s", "one-time setup in seconds"),
        ("--wall-s", "synchronized end-to-end seconds per job"),
    ):
        parser.add_argument(option, nargs=2, required=True,
                            metavar=("BASELINE", "CANDIDATE"), help=help_text)
    parser.add_argument("--jobs", type=int, required=True, help="jobs sharing one setup")
    parser.add_argument("--uncertainty-s", required=True, help="uncertainty in total seconds saved")
    parser.add_argument("--error", nargs=4, action="append", required=True,
                        metavar=("METRIC", "ERROR", "lt|le", "LIMIT"),
                        help="repeat with the original strict (lt) or inclusive (le) bound")
    try:
        with localcontext() as context:
            context.traps[Inexact] = True  # Never rank a rounded-away timing difference.
            outcome, detail = compare(parser.parse_args())
    except (ValueError, DecimalException) as exc:
        parser.error(f"invalid comparison: {exc}")
    print(outcome, detail)
    return 0 if outcome == "FASTER_REVIEW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
