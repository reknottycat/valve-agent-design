"""Conditional questions about access to a seated pose and axial face direction.

Input: one nominal coaxial profile, independently bound to reference lines. A
passage is a contiguous set of axial intervals. Members are annular envelopes.
No product names, CAD interpretation, installation instructions, dimension
output, sequence planning, spring model or acceptance decision.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from math import asin, isclose, pi
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alternate_support import length
from path_questions import label
from research_trace import require, table

HEADER = ("revision\tstate\tframe\towner\tfeature\tkind\tz0_mm\tz1_mm\t"
          "inner_d_mm\touter_d_mm\tsplit_chord_mm\tbasis")
LITERAL = re.compile(r"(?<![A-Za-z0-9._+\-])(-?[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9_]|[.][0-9])")


@dataclass(frozen=True)
class Section:
    owner: str
    feature: str
    lo: Decimal
    hi: Decimal
    inner: Decimal | None
    outer: Decimal | None
    chord: Decimal | None
    refs: tuple[str, ...]

    @property
    def tag(self):
        return self.owner + "/" + self.feature


def parse(text, refs):
    passage, members, names, scope = [], [], set(), None
    for rev, state, frame, owner, feature, kind, low, high, inner, outer, gap, basis in table(text, HEADER):
        require(all(label(v) and "/" not in v for v in (rev, state, frame, owner, feature)),
                "BAD_SECTION_ID")
        current = rev, state, frame
        scope = scope or current
        require(current == scope, "MIXED_SECTION_SCOPE")
        require((owner, feature) not in names and len(names) < 128, "DUPLICATE_OR_EXCESS_SECTION")
        names.add((owner, feature))
        keys = tuple(basis.split(","))
        require(set(keys) <= set(refs) and len(set(keys)) == len(keys), "UNKNOWN_SECTION_SOURCE")
        # A lexical lower bound on provenance. No conversions or supplied
        # arithmetic. Semantic identity, datum and units still need review.
        original = " ".join(refs[k].replace("−", "-") for k in keys)
        values = {Decimal(s) for s in LITERAL.findall(original)}
        for field in (low, high, inner, outer, gap):
            if field != "-":
                require(length(field) in values, "DIMENSION_NOT_IN_CITED_FACTS")
        # '-' on a solid's inside means an outer envelope only. Do not
        # silently allow a chord check without an actual inner dimension.
        require(inner != "-" or (kind == "member" and gap == "-"), "MISSING_INNER_DIAMETER")
        row = Section(owner, feature, length(low), length(high),
                      None if inner == "-" else length(inner),
                      None if outer == "-" else length(outer),
                      None if gap == "-" else length(gap), keys)
        require(row.lo < row.hi and (row.inner is None or row.inner >= 0), "BAD_SECTION_BOUNDS")
        if kind == "passage":
            require(row.inner > 0 and row.outer is None and row.chord is None, "BAD_PASSAGE")
            passage.append(row)
        else:
            require(kind == "member" and row.outer is not None and row.outer > (row.inner or 0),
                    "BAD_MEMBER")
            require(row.chord is None or (row.inner > 0 and
                    0 < row.chord < (row.outer + row.inner) / 2), "BAD_SPLIT_CHORD")
            members.append(row)
    passage.sort(key=lambda r: r.lo)
    require(members and (passage or len(members) >= 2), "INSUFFICIENT_PROFILE")
    require(len({p.owner for p in passage}) <= 1
            and not {p.owner for p in passage}.intersection(m.owner for m in members),
            "AMBIGUOUS_PASSAGE_OR_MOVING_MEMBER")
    require(all(a.hi == b.lo for a, b in zip(passage, passage[1:])), "DISCONTINUOUS_PASSAGE")
    return passage, members


def circular_bound(body, opening):
    """Compare perimeter reduction with the missing arc on the mean circle.

    Necessary condition only, with constant radial section and centreline arc,
    near-circular shape, no out-of-plane motion or overlapping ends. The split
    is the straight chord at the mean circle in the recorded seated geometry.
    """
    if body.chord is None:
        return "CHECK_CHANGE_OF_SECTION"
    diameter = (body.inner + body.outer) / 2
    arc = float(diameter) * asin(float(body.chord / diameter))
    demand = pi * float(body.outer - opening)
    # Floating-point guard, never a tolerance for production measurements.
    if isclose(demand, arc, rel_tol=1e-12):
        return "CHECK_END_BOUNDARY"
    if demand > arc:
        return "CHECK_ENDS_BEFORE_PASSAGE"
    return "CHECK_RECOVERY_AND_CLEARANCE"


def cite(*rows):
    return " ".join(f"[{key}]" for key in dict.fromkeys(k for row in rows for k in row.refs))


def access(passage, body):
    if not passage:
        return
    if body.lo < passage[0].lo or body.hi > passage[-1].hi:
        yield ("OUTSIDE_RECORDED_SPAN", body.tag, cite(body))
        return
    occupied = [p for p in passage if p.lo < body.hi and body.lo < p.hi]
    limiting = min(occupied, key=lambda p: p.inner)
    if body.outer >= limiting.inner:
        kind = "NOMINAL_BOUNDARY" if body.outer == limiting.inner else "SEATED_ENVELOPE_CONFLICT"
        yield (kind, body.tag + " @ " + limiting.tag, cite(body, limiting))
        return
    # A possible path from either end. Neither free access nor disassembly
    # sequence is assumed. The first limiting land, not only the seat, matters.
    for side, prior in (("+z", reversed([p for p in passage if p.lo >= body.hi])),
                        ("-z", (p for p in passage if p.hi <= body.lo))):
        for p in prior:
            if body.outer < p.inner:
                continue
            label = ("PASSAGE_BOUNDARY" if body.outer == p.inner else
                     circular_bound(body, p.inner))
            yield (label, f"{body.tag} from {side} via {p.tag} to {limiting.tag}",
                   cite(body, p, limiting))
            # Do not stop at an early shoulder. A later one could be narrower.


def contacts(members):
    for a, b in combinations(members, 2):
        if a.owner == b.owner:
            continue
        low, high = sorted((a, b), key=lambda f: f.lo)
        if max(low.inner or 0, high.inner or 0) >= min(low.outer, high.outer):
            continue
        if low.inner is None or high.inner is None:
            if low.hi == high.lo:
                yield ("CHECK_FACE_FOOTPRINT", f"{high.tag}>{low.tag} -z | {low.tag}>{high.tag} +z",
                       cite(high, low))
            elif low.hi > high.lo:
                yield ("CHECK_VOLUME_FOOTPRINT", f"{low.tag} | {high.tag}", cite(low, high))
            continue
        if low.hi == high.lo:
            yield ("NORMAL_ONLY", f"{high.tag}>{low.tag} -z | {low.tag}>{high.tag} +z",
                   cite(high, low))
        elif low.hi > high.lo:
            yield ("OVERLAPPING_ENVELOPES", f"{low.tag} | {high.tag}", cite(low, high))


TEXT = {
    "CHECK_ENDS_BEFORE_PASSAGE": "入口所需周向缩减超过开口可让出的弧长。端部相遇时外廓能否过孔？",
    "CHECK_END_BOUNDARY": "理想周向预算临界。须核算不确定性，不能判断可通过。",
    "CHECK_RECOVERY_AND_CLEARANCE": "周向预算未排除此路径。仍须核查干涉、变形、复位与取出。",
    "CHECK_CHANGE_OF_SECTION": "就位处容得下，沿途有更窄的截面。谁提供变形或另一条路径？",
    "PASSAGE_BOUNDARY": "通过截面处于名义边界，实际余量未知。",
    "NOMINAL_BOUNDARY": "就位处在名义边界，不能推断活动量。",
    "SEATED_ENVELOPE_CONFLICT": "就位处外廓不相容。核对截面、状态及是否存在变形。",
    "OUTSIDE_RECORDED_SPAN": "记录未覆盖该件的完整轴向范围。",
    "NORMAL_ONLY": "若为无黏结平面单侧接触，箭头表示可能的压向力。反向力由什么界面提供？",
    "CHECK_FACE_FOOTPRINT": "只知外廓和端面等高，内界未知。若另证实存在单侧接触，箭头才表示可能的压向力。反向力由什么界面提供？",
    "CHECK_VOLUME_FOOTPRINT": "外廓投影相交，内界未知。需核对实体占用区域及避让形状。",
    "OVERLAPPING_ENVELOPES": "局部包络相交。先核对拓扑，不能认定接触或干涉。",
}


def questions(passage, members, graph_nodes=()):
    rows = [r for m in members for r in access(passage, m)]
    rows.extend(contacts(members))
    header = ["PROVENANCE_UNVERIFIED 仅核过数字在引文中出现。必须另核字段、单位、版本、坐标与实体身份。",
              "独立截面筛查。只以所给同轴圆截面为条件，未识别实际入口与装配次序。",
              "开口比较另假设同层、近圆、中性弧保长、厚度不变且端部不越过。"]
    if not passage:
        header.append("MISSING_PASSAGE_PROFILE 未提供通路截面，无法判断能否进入或退出。")
    unbound = sorted({row.owner for row in [*passage, *members]} - set(graph_nodes))
    if unbound:
        header.append("UNBOUND_SECTION_OWNER " + "、".join(unbound) +
                      " 未对应到研究图节点。仅列为独立线索，不能并入已选路径。")
    if any(m.chord is not None and m.chord >= m.inner for m in members):
        header.append("CHECK_CUT_GEOMETRY 弦长仅指中性圆。请独立核查端部形状，不能假设全厚度均有平行切口。")
    for a, b in combinations(members, 2):
        if (a.owner != b.owner and max(a.lo, b.lo) <= min(a.hi, b.hi)
                and max(a.inner or 0, b.inner or 0) == min(a.outer, b.outer)):
            header.append(f"REVIEW_RADIAL_BOUNDARY {a.tag} | {b.tag} {cite(a, b)} "
                          "径向边界相合，核对容差和卡边。未建立轴向承载面。")
    body = [f"{kind} {witness} {basis}　{TEXT[kind]}" for kind, witness, basis in rows]
    return header + body + ["核查进入、保持、退出及恢复。无提示不证明可装、能承载或可安全使用。HOLD。"]


def screen(text, refs):
    return questions(*parse(text, refs))
