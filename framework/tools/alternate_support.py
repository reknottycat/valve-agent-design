"""Screen projected axial faces for possible load paths around a working member.

This is a question generator, not a reaction/strength calculation. Start from
horizontal outer rectangles and an existing working path. A driven lower face
may descend onto a stationary upper face. Further stationary faces must already
be level. Any new route to the support that omits the working member merits
checking for lost follow-up, contact or uneven load. Never infer real contact
from outer bounds, or absence of risk from an empty result.
"""
import argparse
from collections import defaultdict, deque
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contact_order import HEADER as MOTION_HEADER, classify

HEADER = "revision\tstate\tframe\tmember\tface\tnormal\tx0_mm\tx1_mm\ty0_mm\ty1_mm\tz_mm\tbasis"
RESULT = "question\tmembers\tprojected_faces\tbasis"


@dataclass(frozen=True)
class Face:
    member: str
    name: str
    normal: str
    x0: Decimal
    x1: Decimal
    y0: Decimal
    y1: Decimal
    z: Decimal
    basis: str

    def overlaps(self, other):
        return (max(self.x0, other.x0) < min(self.x1, other.x1) and
                max(self.y0, other.y0) < min(self.y1, other.y1))

    def boundary_only(self, other):
        return (not self.overlaps(other)
                and max(self.x0, other.x0) <= min(self.x1, other.x1)
                and max(self.y0, other.y0) <= min(self.y1, other.y1))

    def covers_overlap(self, low, high):
        return (self.x0 <= max(low.x0, high.x0) and self.x1 >= min(low.x1, high.x1)
                and self.y0 <= max(low.y0, high.y0) and self.y1 >= min(low.y1, high.y1))


def length(field):
    if not re.fullmatch(r"-?[0-9]{1,9}(?:\.[0-9]{1,10})?", field):
        raise ValueError("EXPECTED_FINITE_DECIMAL_MM")
    return Decimal(field)


def read_faces(lines):
    if not lines or lines[0] != HEADER or not 1 < len(lines) <= 513:
        raise ValueError("INVALID_FACE_TABLE")
    scope, names, faces = None, set(), []
    for line in lines[1:]:
        cells = line.split("\t")
        if len(cells) != 12 or any(not s.strip() or s.strip() != s or s in ("?", "-")
                                   or ">" in s or "|" in s for s in cells):
            raise ValueError("BAD_FIELD_OR_MISSING_BASIS")
        scope = scope or cells[:3]
        if cells[:3] != scope:
            raise ValueError("MIXED_REVISION_STATE_OR_FRAME")
        f = Face(*cells[3:6], *map(length, cells[6:11]), cells[11])
        if f.normal not in ("+z", "-z") or f.name in names or f.x0 >= f.x1 or f.y0 >= f.y1:
            raise ValueError("BAD_FACE")
        faces.append(f)
        names.add(f.name)
    return scope, faces


def witness(start, support, graph, exclude=None):
    """One shortest simple route. Alternate routes cannot traverse the working node."""
    queue = deque([(start, [])])
    seen = set()
    while queue:
        member, path = queue.popleft()
        if member in seen or member == exclude:
            continue
        seen.add(member)
        if member == support:
            return path
        for pair in graph[member]:
            queue.append((pair[1].member, path + [pair]))
    return None


def record(question, pairs):
    sequence = [pairs[0][0].member] + [up.member for _, up in pairs]
    return (question, ">".join(sequence),
            "|".join(down.name + ">" + up.name for down, up in pairs),
            "|".join(dict.fromkeys(f.basis for pair in pairs for f in pair)))


def screen(lines, *, driver, working, support, stroke="?", alerts=None):
    if alerts is None:
        alerts = []
    scope, faces = read_faces(lines)
    roles = {driver, working, support}
    if len(roles) != 3 or not roles.issubset({f.member for f in faces}):
        raise ValueError("NEED_THREE_DISTINCT_MEMBERS")
    if stroke != "?" and length(stroke) < 0:
        raise ValueError("NEGATIVE_STROKE")
    moving, at_rest = [], defaultdict(list)
    for low in faces:
        if low.normal != "-z" or low.member == support:
            continue
        candidates = []
        for high in faces:
            if high.normal != "+z" or high.member in (low.member, driver):
                continue
            if not low.overlaps(high):
                if low.boundary_only(high) and (low.z == high.z or
                                                (low.member == driver and low.z > high.z)):
                    alerts.append(("REVIEW_EDGE_OR_CORNER", low.name, high.name, "-"))
                continue
            if low.member == driver and low.z >= high.z:
                candidates.append(high)
            elif low.member != driver and low.z == high.z:
                at_rest[low.member].append((low, high))
        # Do not jump straight through an intervening pad to its backing.
        # A partly exposed patch can still be approached. Projected coverage
        # is only a screening assumption: cutouts require separate patches.
        for high in candidates:
            cover = next((f for f in candidates
                          if f.z > high.z and f.covers_overlap(low, high)), None)
            if cover is None:
                moving.append((low, high))
            else:
                alerts.append(("REVIEW_OCCLUSION", low.name, high.name, cover.name))

    # The reference is a direct, initially touching driver-to-working interface.
    # The working member may compress; sustained force is never assumed.
    first = next((p for p in moving if p[1].member == working and p[0].z == p[1].z), None)
    tail = witness(working, support, at_rest)
    if first is None or tail is None:
        raise ValueError("UNRESOLVED_WORKING_PATH")
    rows = [record("REFERENCE_ONLY", [first] + tail)]
    head = ["axial", scope[0], scope[1], driver, scope[2], "-z"]
    for low, high in moving:
        if high.member == working:
            continue
        remainder = witness(high.member, support, at_rest, exclude=working)
        if remainder is None:
            continue
        gap = str(low.z - high.z)
        # Check a hypothetical full stroke, not that it occurs or can be forced.
        status = classify([MOTION_HEADER,
                           "\t".join(head + ["stroke", "drive", stroke, stroke, "assumed_end"]),
                           "\t".join(head + ["plane", "interface", gap, gap, high.basis])])[0][2]
        label = {"REACHABLE": "CHECK_LOAD_SHARING", "EXCLUDED": "BEYOND_ASSUMED_TRAVEL",
                 "UNRESOLVED": "CHECK_AVAILABLE_TRAVEL"}[status]
        rows.append(record(label, [(low, high)] + remainder))
    if len(rows) == 1:
        alerts.append(("NO_VISIBLE_BRANCH_IS_NOT_CLEARANCE", driver, support, "-"))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("table", type=Path)
    for role in ("driver", "working", "support"):
        p.add_argument("--" + role, required=True)
    p.add_argument("--stroke-mm", default="?", help="Hypothetical total -z movement from this pose")
    args = p.parse_args()
    alerts = []
    try:
        rows = screen(args.table.read_text(encoding="utf-8").splitlines(), driver=args.driver,
                      working=args.working, support=args.support, stroke=args.stroke_mm, alerts=alerts)
    except (OSError, ValueError) as error:
        print("BLOCKED", error, file=sys.stderr)
        return 2
    print(RESULT)
    for row in rows:
        print(*row, sep="\t")
    for alert in alerts:
        print(*alert, sep="\t", file=sys.stderr)
    print("Questions only. Check actual bearing area, remaining travel, reaction and response.",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
