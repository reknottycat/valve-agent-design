"""Questions about declared functional paths and optional unlabelled cuboids.

No catalogue of failures or component names. Separate configurations, preserve
unknowns, and look for a bypass without relying on the author's branch list.
Output is a research question, never a verified interface, travel or force.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alternate_support as axial
from research_trace import require, table

FOCUS = "mode\tdriver\tworking\tsupport\taxis\tref\treason"
LINKS = "state\tstart\tend\tstatus\tref\tbasis"
PARTS = "revision\tstate\tframe\tmember\tblock\tx0_mm\tx1_mm\ty0_mm\ty1_mm\tz0_mm\tz1_mm\tbasis"
LABEL = re.compile(r"[^\s>|\[\],\t?]{1,64}")


@dataclass(frozen=True)
class Edge:
    start: str
    end: str
    status: str
    ref: str


def label(value):
    return value not in ("-", "?") and LABEL.fullmatch(value)


def parse(focus, links, sources):
    rows = list(table(focus, FOCUS))
    require(len(rows) == 1, "NEED_ONE_FOCUS")
    mode, start, via, end, axis, ref, reason = rows[0]
    require(mode in {"map", "boxes", "unknown"} and ref in sources, "UNKNOWN_MODE_OR_REF")
    roles = start, via, end
    if mode == "unknown":
        require(roles == ("-", "-", "-"), "NO_ROLES_FOR_UNKNOWN")
    else:
        require(all(map(label, roles)) and len(set(roles)) == 3, "NEED_DISTINCT_ROLES")
    require(re.fullmatch(r"[+-][xyz]", axis) if mode == "boxes" else axis == "-",
            "NEED_ONE_SIGNED_AXIS_FOR_BOXES_ONLY")
    graphs, keys = defaultdict(list), set()
    if links.splitlines() != [LINKS] or mode != "unknown":
        for state, a, b, status, src, _ in table(links, LINKS):
            key = state, a, b
            require(all(map(label, key)) and a != b and key not in keys, "AMBIGUOUS_LINK")
            require(status in ("seen", "if", "unknown", "blocked") and src in sources,
                    "NEED_LINK_STATUS_AND_SOURCE")
            keys.add(key)
            graphs[state].append(Edge(a, b, status, src))
    require(len(keys) <= 96 and len(graphs) <= 8, "GRAPH_TOO_LARGE")
    return mode, roles, axis, ref, graphs


def path(edges, roles, *, bypass, conditional, budget=8192):
    """Simple paths only. Never stitch two witnesses together across a cycle."""
    start, via, end = roles
    out = defaultdict(list)
    for edge in edges:
        if edge.status == "seen" or (conditional and edge.status == "if"):
            out[edge.start].append(edge)
    frontier = deque([(start, (), {start})])
    while frontier:
        node, steps, visited = frontier.popleft()
        if node == end:
            if (via in visited) != bypass:
                return steps
            continue
        for edge in out[node]:
            budget -= 1
            require(budget >= 0, "PATH_SEARCH_LIMIT")
            if edge.end not in visited and not (bypass and edge.end == via):
                frontier.append((edge.end, steps + (edge,), visited | {edge.end}))
    return ()


def questions(edges, roles):
    start, via, end = roles
    for bypass, title in [(False, "经过工作环节"), (True, "绕开工作环节")]:
        witness = path(edges, roles, bypass=bypass, conditional=False)
        if not witness:
            witness = path(edges, roles, bypass=bypass, conditional=True)
        if witness:
            route = ">".join([start] + [e.end for e in witness])
            refs = " ".join(f"[{e.ref}]" for e in witness)
            grade = "含条件" if any(e.status == "if" for e in witness) else "作者标有依据"
            yield f"{title}（{grade}） {route} {refs}。各段能同时成立吗？"
        elif bypass:
            yield f"图内未找到绕开 {via} 的有效候选。若它失去作用，哪项独立约束先介入？"
        else:
            yield f"尚未连通 {start} 经 {via} 到 {end}。缺哪一段，或是否选错了功能终点？"
    for e in edges:
        if e.status in ("unknown", "blocked"):
            yield f"未用于连通判断 {e.start}>{e.end} ({e.status}) [{e.ref}]。依据在这一状态仍适用吗？"
    # Also ask about branches that stop before reaching a functional consequence.
    reachable, returning = {start}, {end}
    live = [e for e in edges if e.status in ("seen", "if")]
    for _ in range(len(live)):
        reachable.update(e.end for e in live if e.start in reachable)
        returning.update(e.start for e in live if e.end in returning)
    for node in sorted(reachable - returning - {start}):
        yield f"{node} 的后续未追到 {end}。有独立去向、阻断证据或另一可观察后果吗？"
    for node in sorted(returning - reachable - {end}):
        yield f"{node} 缺来自 {start} 的上游依据。前提如何触发？"


def projected(parts, axis, sources):
    """Map the independently selected direction to local -z by signed permutation."""
    require(re.fullmatch(r"[+-][xyz]", axis), "BAD_AXIS")
    longitudinal = "xyz".index(axis[-1])
    transverse = [i for i in range(3) if i != longitudinal]
    lines, boxes, blocks = [axial.HEADER], [], set()
    for revision, state, frame, member, block, *tail in table(parts, PARTS):
        *coords, ref = tail
        require(all(map(label, (revision, state, frame, member, block))) and ref in sources,
                "MISSING_DIMENSION_SOURCE")
        require((member, block) not in blocks and len(blocks) < 256, "DUPLICATE_OR_EXCESS_BLOCK")
        blocks.add((member, block))
        spans = [(axial.length(a), axial.length(b)) for a, b in zip(coords[::2], coords[1::2])]
        require(all(a < b for a, b in spans), "DEGENERATE_BLOCK")
        boxes.append((member, spans))
        plane = [format(q, "f") for i in transverse for q in spans[i]]
        lo, hi = spans[longitudinal]
        if axis[0] == "+":
            lo, hi = -hi, -lo
        for sign, z in (("-z", lo), ("+z", hi)):
            face = f"{member}/{block}/{sign}"
            lines.append("\t".join([revision, state, frame, member, face, sign,
                                    *plane, format(z, "f"), ref]))
    axial.read_faces(lines)  # require one scope before comparing any two members
    for (a, x), (b, y) in combinations(boxes, 2):
        if a != b and all(max(p, r) < min(q, s) for (p, q), (r, s) in zip(x, y)):
            raise ValueError("INTERSECTING_MEMBER_ENVELOPES_NEED_REVIEW")
    return lines


def screen(focus, links, sources, parts=None):
    mode, roles, axis, ref, graphs = parse(focus, links, sources)
    if mode == "unknown":
        return ["HOLD 暂无适用模型。先找能把功能、约束和观察对应起来的证据。"]
    messages = [f"研究问题 [{ref}]。角色与连线由研究者指定，程序无法证明事实或因果。"]
    vertices = {v for edges in graphs.values() for e in edges for v in (e.start, e.end)}
    absent = [role for role in roles if role not in vertices]
    if absent:
        start, via, end = roles
        messages.append("UNBOUND_ROLE " + "、".join(absent) +
                        f" 未绑定到单独节点。图中文字尚未连通 {start} 经 {via} 到 {end}。"
                        "请分开实体与功能，核对名称。暂不推断物理断路。")
    else:
        for state, edges in graphs.items():
            messages.append(f"申报状态 {state}")
            messages.extend(questions(edges, roles))
    if len(graphs) < 2:
        messages.append("还没有独立列出变化前后。切换状态会使哪一个必要条件失效？")
    if mode == "boxes":
        require(parts is not None, "NO_BOX_TABLE")
        driver, working, support = roles
        flags = []
        rows = axial.screen(projected(parts, axis, sources), driver=driver, working=working,
                            support=support, stroke="?", alerts=flags)
        messages.append(f"仅按原始包络和所选 {axis} 单轴方向投影，未带入行程。")
        for kind, route, patches, refs in rows:
            labels = " ".join(f"[{code}]" for code in refs.split("|"))
            if kind == "REFERENCE_ONLY":
                messages.append(f"名义基准路径 {route} {labels}。真实工作界面是否相符？")
            else:
                messages.append(f"待核的另一条路径 {route} {labels}。实际行程能到达吗，谁先介入？")
            messages.append("投影面 " + patches)
        for flag in flags:
            messages.append("需核实边界、遮挡或漏项 " + " ".join(flag))
        messages.append("只列局部投影及其一条支承见证。方向、材料、变形、面形和行程均须单独核实。")
    messages.append("从就位状态倒推进入、退出及恢复。哪一段通路最受限，哪种余量会先耗尽？"
                    "逐个检查接触在运动反向后能否继续按所需方向传力。")
    messages.append("候选不能证明接触、载荷或失效，未检出也不能排除。请追到可观察的功能并给出反例。产品 HOLD。")
    return messages
