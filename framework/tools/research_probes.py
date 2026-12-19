"""Propose discriminating observations and missing interfaces, never infer truth.

Use only the first batch. A declared graph can be incomplete: the source scan
does not use chosen roles or discard a record because it has no graph node.
"""
from __future__ import annotations
from collections import defaultdict, deque
from itertools import combinations
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from path_questions import parse

LIVE = {"seen", "if"}


def reachable(edges, start, end, *, remove=None, allow=None):
    """Directed reachability, permitting at most one explicitly named unknown."""
    out = defaultdict(set)
    for edge in edges:
        if edge != remove and (edge.status in LIVE or (edge.status == "unknown" and edge == allow)):
            out[edge.start].add(edge.end)
    reached, queue = {start}, deque([start])
    while queue:
        node = queue.popleft()
        if node == end:
            return True
        for other in out[node] - reached:
            reached.add(other)
            queue.append(other)
    return False


def pivotal(edges, start, end):
    """Single-edge counterfactuals, holding every other declaration constant."""
    if reachable(edges, start, end):
        for edge in edges:
            if edge.status in LIVE and not reachable(edges, start, end, remove=edge):
                yield "CUT", edge
    else:
        for edge in edges:
            if edge.status == "unknown" and reachable(edges, start, end, allow=edge):
                yield "GAP", edge


def joint_changes(edges, start, end):
    """Inclusion-minimal two-link counterfactuals. Never activate blocked edges."""
    live = reachable(edges, start, end)
    singles = {edge for _,edge in pivotal(edges, start, end)}
    pool = [e for e in edges if e not in singles and
            (e.status in LIVE if live else e.status == "unknown")]
    for left, right in combinations(pool, 2):
        rest = [e for e in edges if e not in (left, right)]
        if live:
            if not reachable(rest, start, end):
                yield "JOINT_CUT", left, right
        else:
            # Temporarily admit just these two unknowns. The stored graph
            # remains unchanged, including all competing blocked links.
            rest.extend(type(e)(e.start, e.end, "if", e.ref) for e in (left, right))
            if reachable(rest, start, end):
                yield "JOINT_GAP", left, right


def direction_checks(edges, start, end):
    """A reversed declaration might explain a gap. No force sign is assumed."""
    if reachable(edges, start, end):
        return
    for edge in edges:
        if edge.status in LIVE:
            flipped = type(edge)(edge.end, edge.start, edge.status, edge.ref)
            if reachable([flipped, *(e for e in edges if e != edge)], start, end):
                yield edge


def key(text):
    return unicodedata.normalize("NFKC", text).casefold()


def mentions(names, text):
    raw = key(text)
    matches = []
    for name in sorted(set(names), key=lambda n: (-len(n), n)):
        term = key(name)
        if len(term) < 2:
            continue
        pattern = re.escape(term)
        if term.isascii():
            pattern = "(?<![a-z0-9_])" + pattern + "(?![a-z0-9_])"
        for hit in re.finditer(pattern, raw):
            if not any(i <= hit.start() and hit.end() <= j for i, j, _ in matches):
                matches.append((*hit.span(), name))
    return {name for _, _, name in matches}


def source_hints(sources, graphs):
    """Only unconnected pairs explicitly named in the same original record."""
    edges = [edge for state in graphs.values() for edge in state]
    nodes = {node for e in edges for node in (e.start, e.end)}
    linked = {frozenset((e.start, e.end)) for e in edges}
    used = {e.ref for e in edges}
    for ref, raw in sources.items():
        line = raw.split(" ", 1)[1]
        names = mentions(nodes, line)
        missing = [pair for pair in combinations(sorted(names), 2) if frozenset(pair) not in linked]
        if missing:
            for u, v in missing[:3]:
                yield f"PAIR [{ref}] {u} 与 {v} 同见于原文但图中未直接相连。是否同件、相邻、另有中介或只是并列？"
        elif ref not in used:
            yield f"UNLINKED [{ref}] 此记录未被图引用。是否与边界、另一状态或对照相关？"


def terms(text):
    """Lightweight candidate generation, independent of naming or a parts list."""
    normalized = key(text)
    tokens = set(re.findall(r"[a-z][a-z0-9_]{2,}", normalized))
    for chunk in re.findall(r"[\u3400-\u9fff]+", normalized):
        for size in (2, 3, 4):
            tokens.update(chunk[i:i + size] for i in range(len(chunk) - size + 1))
    return tokens


def related_sources(sources, used):
    """Rare repeated phrases can connect an omitted record to a cited one.

    Return record pairs only. Units, terminology and multiple occurrences
    cannot establish physical identity, order, contact or force.
    """
    inverted = defaultdict(list)
    for ref, raw in sources.items():
        for token in terms(raw.split(" ", 1)[1]):
            inverted[token].append(ref)
    weight = defaultdict(int)
    for token, refs in inverted.items():
        if len(refs) not in (2, 3):
            continue
        for left, right in combinations(sorted(refs), 2):
            if (left in used) == (right in used):
                continue
            weight[(left, right)] += min(8, len(token)) ** 2
    picked = set()
    for pair in sorted(weight, key=lambda p: (-weight[p], p)):
        if weight[pair] < 9:
            continue
        missing, = set(pair) - used
        if missing in picked:
            continue
        picked.add(missing)
        yield pair


def prompts(focus, links, sources):
    mode, roles, _, _, graphs = parse(focus, links, sources)
    if mode == "unknown":
        return []
    messages = ["仅从初始记录和申报关系提出核对问题。词语共现、图中断开均不能作为物理结论。"]
    used = {e.ref for edges in graphs.values() for e in edges}
    pairs = list(related_sources(sources, used))
    for first, second in pairs[:4]:
        messages.append(f"RECHECK [{first}] [{second}] 有相近文字。先查是否同一实体、同一基准和可兼容的状态。")
    messages.extend(list(source_hints(sources, graphs))[:10])
    start, middle, end = roles
    for state, edges in graphs.items():
        vertices = {v for e in edges for v in (e.start, e.end)}
        if not {start, end} <= vertices:
            messages.append(f"INCOMPLETE {state} 的起点或功能终点仍未对应。禁止跨状态拼接。")
            continue
        for kind, edge in sorted(pivotal(edges, start, end),
                                 key=lambda pair: (pair[1].status == "seen", pair[1].ref,
                                                   pair[1].start, pair[1].end))[:5]:
            question = ("仅使此边不成立，图内路径即断。找哪项独立观察能区分替代路径和这条路径？"
                        if kind == "CUT" else
                        "仅让此未知边成立就能连通。哪份记录能确认它在此状态是否存在？")
            messages.append(f"{kind} {state} {edge.start}>{edge.end} [{edge.ref}] {question}")
        for kind, first, second in list(joint_changes(edges, start, end))[:3]:
            question = ("单独改变任一条不够。哪种共同变化可能同时切断它们？" if kind == "JOINT_CUT" else
                        "图中这两项未知须同时成立才形成这条候选路径。能否同时满足？")
            messages.append(f"{kind} {state} {first.start}>{first.end} [{first.ref}] 与 "
                            f"{second.start}>{second.end} [{second.ref}] {question}")
        for edge in list(direction_checks(edges, start, end))[:3]:
            messages.append(f"DIRECTION {state} {edge.start}>{edge.end} [{edge.ref}] "
                            "仅反转此边会改变图内连通性。核对实际作用对象、方向和是否会分离，禁止自行反转关系。")
    messages.append("把界面分成动作前、动作中和动作后。先后顺序反过来时，功能后果还会发生吗？HOLD。")
    return messages
