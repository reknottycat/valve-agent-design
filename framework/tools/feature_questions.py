"""Discover candidate transition questions from one existing dimension register.

Discover feature families by dimension suffix, not part names. The register
does not identify the axis, contact topology, sequence or meaning of a gap.
Never automatically transfer its values as an approved section model.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from itertools import combinations
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alternate_support import length
from research_trace import require

HEADER = ["parameter", "value", "unit", "source_class"]
FAMILY = re.compile(r"([A-Za-z][A-Za-z0-9_]*)_(ID|OD|D|z|gap)")
PAIR = re.compile(r"\[\s*([^,\s]+)\s*,\s*([^,\s]+)\s*\]")


@dataclass(frozen=True)
class Feature:
    name: str
    lo: Decimal
    hi: Decimal
    inner: Decimal | None
    outer: Decimal
    generic: bool
    gap: bool
    rows: tuple[int, ...]


def features(text):
    reader = csv.reader(StringIO(text.lstrip("\ufeff")), strict=True)
    require(next(reader, None) == HEADER, "UNKNOWN_DIMENSION_TABLE")
    fields, classes = {}, set()
    for i, row in enumerate(reader, 2):
        require(len(row) == 4 and all(c.strip() for c in row) and i <= 5001, "BAD_DIMENSION_ROW")
        key, value, unit, source = row
        require(key == key.strip() and key not in fields, "DUPLICATE_OR_AMBIGUOUS_KEY")
        fields[key] = (value, unit, i)
        classes.add(source)
    require(len(classes) == 1, "MIXED_SOURCE_CLASSES")
    require("units" in fields and fields["units"][0] in ('"mm"', "mm"), "NEED_MM_REGISTER")
    groups = {}
    for key, (value, unit, i) in fields.items():
        match = FAMILY.fullmatch(key)
        if not match:
            continue
        name, tag = match.groups()
        if tag == "z" and name.endswith("_closed"):
            name = name[:-7]
        group = groups.setdefault(name, {})
        require(tag not in group, "AMBIGUOUS_AXIAL_POSE")
        group[tag] = (value, unit, i)
    result = []
    for name in sorted(groups):
        cols = groups[name]
        if "z" not in cols or not ({"D", "OD"} & set(cols)):
            continue
        require(not {"D", "OD"} <= set(cols), "AMBIGUOUS_DIAMETER")
        require(all(unit in ("mm", "mm unless noted") for _, unit, _ in cols.values()),
                "UNSUPPORTED_UNITS")
        span = PAIR.fullmatch(cols["z"][0])
        if not span:  # single stations cannot define a swept axial extent
            continue
        lo, hi = map(length, span.groups())
        outer = length(cols["D" if "D" in cols else "OD"][0])
        inner = length(cols["ID"][0]) if "ID" in cols else None
        require(lo < hi and outer > 0 and (inner is None or 0 <= inner < outer), "INVALID_BOUNDS")
        if "gap" in cols:
            require(length(cols["gap"][0]) >= 0, "INVALID_GAP")
        result.append(Feature(name, lo, hi, inner, outer, "D" in cols, "gap" in cols,
                              tuple(sorted(i for _, _, i in cols.values()))))
    require(len(result) <= 128, "REVIEW_LARGE_REGISTER")
    return result


def locate(*features):
    return " ".join(f.name + "[" + ",".join(map(str, f.rows)) + "]" for f in features)


def scan(text, members=()):
    items = features(text)
    # A shared prefix is never proof of a shared part. Only match the
    # declared physical owner on a unique feature and matching dimensions.
    by_name = {}
    for row in members:
        by_name.setdefault(row.feature, []).append(row)
    owners = {}
    for item in items:
        found = by_name.get(item.name, [])
        if len(found) == 1:
            row = found[0]
            if ((item.lo, item.hi, item.outer) == (row.lo, row.hi, row.outer)
                    and (item.inner is None or item.inner == row.inner)):
                owners[item.name] = row.owner
    yield "表内候选，方括号为表记录号（含表头）。请核实同版同轴、直径含义及装配次序。"
    for wall in items:
        if not wall.inner or wall.generic:
            continue
        for part in items:
            if (part.generic or part == wall or not wall.inner < part.outer < wall.outer
                    or not wall.lo <= part.lo < part.hi <= wall.hi
                    or (wall.lo, wall.hi) == (part.lo, part.hi)):
                continue
            pockets = [p for p in items if p.generic and part.outer <= p.outer < wall.outer
                       and wall.lo <= p.lo <= part.lo and part.hi <= p.hi <= wall.hi
                       and (p.lo, p.hi) != (wall.lo, wall.hi)]
            if not pockets:
                yield f"CHECK_NESTING {locate(part, wall)} 外廓与内径的关系需查证。是否同轴、有让位或数据冲突？"
            for pocket in pockets:
                yield (f"CHECK_TRANSIT {locate(part, wall, pocket)} "
                       "局部直径若代表容纳空间，装好后可能相容。沿途更窄的段怎样通过、退出和复位？")
                if part.gap and part.inner:
                    yield (f"CHECK_GAP_MEANING {locate(part)} 若记录的是开口，确认端面、可用周向让量、"
                           "外廓收缩需求及哪个边界先到。不可把任意间隙视为开口弦长。")
    for first, second in combinations(items, 2):
        lo, hi = sorted((first, second), key=lambda x: x.lo)
        if lo.hi == hi.lo and max(lo.inner or 0, hi.inner or 0) < min(lo.outer, hi.outer):
            if hi.name in owners and owners[hi.name] == owners.get(lo.name):
                yield f"SAME_DECLARED_OWNER {locate(hi, lo)} 所给截面将这两段归于同一件。"
                continue
            yield (f"CHECK_FACE_DIRECTION {locate(hi, lo)} 端部轴向位置相合。"
                   "核对实际面、是否同件、反向运动是否分离以及传力方向。")
    yield "仅检查命名与区间匹配的特征，未标注的轴、表面与缺项仍未知。禁止据此传值或放行。HOLD。"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path)
    args = parser.parse_args()
    try:
        raw = args.register.read_bytes()
        messages = list(scan(raw.decode("utf-8-sig")))
    except (OSError, ValueError, csv.Error) as exc:
        print("BLOCKED", exc, file=sys.stderr)
        return 2
    print("SOURCE_SHA256", sha256(raw).hexdigest())
    print(*messages, sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
