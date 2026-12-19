"""Find geometrically reachable interfaces on one rigid, monotone relative motion.

Each trace is a single revision, load state, moving member, frame and signed ray.
All positions are distances along that ray from the same origin, in mm. Include
uncertainty in the bounds. Never infer load capacity or retention from geometry.
"""
import argparse
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
import sys

HEADER = "trace\trevision\tstate\tmember\tframe\tray\tevent\trole\tnear_mm\tfar_mm\tevidence"


def bound(raw):
    if raw == "?":
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValueError("INVALID_DISTANCE") from None
    if not value.is_finite() or value < 0:
        raise ValueError("INVALID_DISTANCE")
    return value


def classify(lines, reviewed_limits=frozenset()):
    if not lines or lines[0] != HEADER or len(lines) < 2:
        raise ValueError("INVALID_TABLE")
    traces, scopes = defaultdict(dict), {}
    for line in lines[1:]:
        cols = line.split("\t")
        if len(cols) != 11 or any(not c.strip() or c.strip() != c for c in cols):
            raise ValueError("INVALID_ROW")
        key, *scope, event, role, near, far, evidence = cols
        if scope != scopes.setdefault(key, scope) or "?" in scope or event in traces[key]:
            raise ValueError("MIXED_FRAME_OR_DUPLICATE")
        if role not in ("drive", "limit", "possible_limit", "interface") or evidence in ("?", "-"):
            raise ValueError("UNKNOWN_ROLE_OR_BASIS")
        # A proposed hard stop is an unverified constraint until another
        # reviewer binds this exact event to load and engagement evidence.
        if role == "limit" and (key, event) not in reviewed_limits:
            role = "possible_limit"
        low, high = bound(near), bound(far)
        if low is not None and high is not None and low > high:
            raise ValueError("REVERSED_INTERVAL")
        traces[key][event] = (role, low, high)

    results = []
    for key, events in traces.items():
        roles = [item[0] for item in events.values()]
        if roles.count("drive") != 1 or "interface" not in roles:
            raise ValueError("NEED_ONE_DRIVE_AND_INTERFACES")
        # Guaranteed stroke must survive every possible earlier limit. Only
        # verified, load-capable limits can prove that farther travel is excluded.
        restraints = [(name, *x) for name, x in events.items() if x[0] != "interface"]
        lower = min(lo if lo is not None else Decimal(0) for _, _, lo, _ in restraints)
        for event, (role, near, far) in events.items():
            if role != "interface":
                continue
            before = [name for name, kind, _, hi in restraints
                      if kind != "possible_limit" and hi is not None and near is not None and hi < near]
            if before:
                status = "EXCLUDED"
            elif far is not None and lower >= far:
                status = "REACHABLE"
            else:
                status = "UNRESOLVED"
            results.append((key, event, status, ",".join(before) or "-"))
    return results


def reviewed(table, basis, review, trusted):
    """Require the controller's independent receipt, not an analyst's label."""
    if sha256(review).hexdigest() != trusted:
        raise ValueError("UNTRUSTED_LIMIT_REVIEW")
    lines = review.decode("utf-8").splitlines()
    header = "table_sha256\ttrace\tevent\tbasis_sha256\tengagement\tload_capacity"
    if not lines or lines[0] != header:
        raise ValueError("INVALID_LIMIT_REVIEW")
    approved = set()
    for row in lines[1:]:
        table_id, key, event, source_id, engagement, capacity = row.split("\t")
        if (table_id != sha256(table).hexdigest() or source_id != sha256(basis).hexdigest()
                or engagement == capacity or (key, event) in approved
                or any(len("".join(x.split())) < 4 or x not in basis.decode("utf-8")
                       for x in (engagement, capacity))):
            raise ValueError("UNBOUND_LIMIT_REVIEW")
        approved.add((key, event))
    return approved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("--basis", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--trusted-sha256")
    args = parser.parse_args()
    try:
        table = args.table.read_bytes()
        limits = frozenset()
        if args.basis or args.review or args.trusted_sha256:
            if not (args.basis and args.review and args.trusted_sha256):
                raise ValueError("INCOMPLETE_LIMIT_REVIEW")
            limits = reviewed(table, args.basis.read_bytes(), args.review.read_bytes(),
                              args.trusted_sha256)
        rows = classify(table.decode("utf-8").splitlines(), limits)
    except (OSError, ValueError) as exc:
        print("BLOCKED", exc, file=sys.stderr)
        return 2
    print("trace\tinterface\tgeometry\tstrictly_before")
    for row in rows:
        print(*row, sep="\t")
    print("Conditional geometry only. No force, failure or product approval.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
