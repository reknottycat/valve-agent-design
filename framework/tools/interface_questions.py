"""Ask about different constraints on one declared interface and about evidence scope.

Use only the investigator's graph, early sources or the requester's own plan
and catalogue. These are retrieval questions. They do not establish a pair,
a clearance, a load direction, a simultaneous state or an observation.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations, product
import re
from unicodedata import normalize

from path_questions import LINKS
from research_probes import mentions
from research_trace import table

# Qualitative vocabulary, independent of the component names. Do not use the
# complete raw record to label an edge: those records may contain many pairs.
CHANNELS = {
    "转动": re.compile(r"扭矩|力矩|转矩|传扭|防转|转动|转角|旋转|抗扭|扭转|止转|"
                       r"\b(?:torque|rotation(?:al)?|anti-rotation|twist)\b"),
    "轴向": re.compile(r"轴向|推力|上推|下压|抬升|升降|提起|止推|轴力|"
                       r"\b(?:thrust|lift|axial(?:ly)?)\b"),
    "横向": re.compile(r"横向|横移|侧推|侧向|径向|径移|导向|侧载|"
                       r"\b(?:radial|lateral|transverse)\b"),
}
DIMENSIONS = {
    "对边": re.compile(r"对边|across[- ]flats"),
    "直径": re.compile(r"轴径|内径|外径|孔径|直径|diameter|\b(?:i\.?d|o\.?d)\b"),
    "宽度": re.compile(r"宽度|槽宽|键宽|舌宽|口宽|块宽|width"),
    "间距": re.compile(r"间距|中心距|节距|spacing|pitch"),
}
QUALIFIER = re.compile(r"^(?:固定|活动|驱动|从动|主动|浮动|移动|旋转|静止|fixed_|moving_)")


def normalized(text):
    return normalize("NFKC", text).casefold()


def aliases(names):
    """A possible short form must have just one owner, including exact labels."""
    lookups = defaultdict(set)
    for name in names:
        primary = normalized(name)
        lookups[primary].add(name)
        short = QUALIFIER.sub("", primary)
        if len(short) >= 2:
            lookups[short].add(name)
    return {key: next(iter(owners)) for key, owners in lookups.items() if len(owners) == 1}


def features(sources, names):
    terms = aliases(names)
    found = defaultdict(lambda: defaultdict(set))
    for ref, line in sources.items():
        text = normalized(line.split(" ", 1)[1])
        owners = {terms[k] for k in mentions(terms, text)}
        # A member named within a record does not bind every number in it.
        # Skip co-mentions, unlabelled records and ambiguous alternatives.
        if len(owners) != 1:
            continue
        owner, = owners
        for kind, pattern in DIMENSIONS.items():
            if pattern.search(text):
                found[owner][kind].add(ref)
    return found


def prompts(links, sources, limit=3):
    """Compare labels on the same pair without joining graphs across states."""
    if limit < 1:
        return []
    pairs = defaultdict(list)
    names = set()
    for state, a, b, status, ref, basis in table(links, LINKS):
        names.update((a, b))
        if status == "blocked":
            continue
        cues = normalized(state + " " + basis)
        channels = {k for k, pattern in CHANNELS.items() if pattern.search(cues)}
        if channels:
            pairs[tuple(sorted((a, b)))].append((channels, ref))
    if not pairs:
        return []
    by_feature = features(sources, names)
    result = []
    for (a, b), facts in sorted(pairs.items()):
        # Two complementary declarations, not two words on one edge.
        witnesses = [(left | right, u, v) for (left, u), (right, v) in combinations(facts, 2)
                     if u != v and left - right and right - left]
        if not witnesses:
            continue
        channels, first, second = witnesses[0]
        references = [first, second]
        for more, u, v in witnesses[1:]:
            if more - channels:
                channels.update(more)
                references.extend(r for r in (u, v) if r not in references)
        # If the dimension occurs on other named members, there is no unique
        # reason to propose these two records as the mating dimensions.
        common = sorted(k for k in set(by_feature[a]) & set(by_feature[b])
                        if sum(k in values for values in by_feature.values()) == 2)
        matches = [(kind, u, v) for kind in common
                   for u, v in product(sorted(by_feature[a][kind]), sorted(by_feature[b][kind]))
                   if u != v]
        extra = ""
        if len(matches) == 1:
            kind, u, v = matches[0]
            u, v = sorted((u, v))
            extra = (f" 另核 [{u}] [{v}] 的{kind}记录能否配对。先查实体身份、基准、方向、"
                     "状态及容差，不能因同名或简称直接配对。")
        motion = (" 若约束建立前发生相对转动，输入运动如何传给输出？" if "转动" in channels
                  else " 若一项约束建立前已有相对移动，会影响哪个输出？")
        refs = " ".join(f"[{ref}]" for ref in references)
        result.append(f"MULTIPLE_CONSTRAINTS {refs} {a} 与 {b} 涉及"
                      + "、".join(sorted(channels)) + "。分别在哪个面、何时开始传递作用？"
                      "同一状态下某方向已受限时，另一方向是否仍能运动？"
                      + extra + motion + " 哪条独立约束可能先起作用？用什么同步观察区分？不要合并不同状态。")
        if len(result) == limit:
            break
    return result


# A positive word in a catalogue never certifies coverage. Missing words only
# identify an observation whose availability should be checked independently.
REQUIREMENTS = (
    ("ORDER", r"换向|反向过程|同步|先后|接续|接替|接力|更早|滞后|时序|先于|何者先|先卸|"
              r"\b(?:before|earlier|during|sequence|synchronous|lag|reversal)\b",
     r"同步时序|同步记录|连续采集|时间历程|带时间戳|synchroni[sz]ed|time.series|time.history",
     "事件先后", "不同静态状态能否区分发生顺序？分别列出可核对的端点和仍需的同一事件记录。"),
    ("RESPONSE", r"受载|承载接触|加载反力|载荷分布|承压印|接触印|反力转移|反力支承|"
                 r"实物|实测|实压|\b(?:under load|contact print|measured response|as.built)\b",
     r"实物受载|实测接触|加载实测|接触印痕试验|measured contact|load.test|measured response",
     "实际响应", "先区分名义几何、条件算例和实测响应。哪些原始观察足以改变决定，哪些只能检验模型前提？"),
    ("COVERAGE", r"所有路径|全部路径|所有路线|任意路径|存在.{0,12}路径|能够绕开|可行.{0,6}路线|"
                 r"\b(?:all routes|every path|exhaustive)\b",
     r"穷举|完整路径集|全域检索|exhaustive|all routes",
     "范围", "单个例子能否回答存在性？要排除整个范围，需要怎样的完备性证明？"),
)


def scope(plan, catalog):
    """Custodian advisory on an already pinned plan. Do not modify its target."""
    if not plan.shelves:
        return ["NO_SOURCE 没有申请来源。该前提仍待取证。"]
    request = normalized(" ".join((plan.premise, plan.inspect, plan.expect, plan.rival)))
    selected = [normalized(" ".join(catalog[s])) for s in plan.shelves]
    notes = []
    for key, intent, coverage, label, question in REQUIREMENTS:
        # A negative or explicitly uncertain catalogue description cannot
        # be used to silence a question just because it names an observation.
        advertised = any(re.search(coverage, entry) and not re.search(
            r"不含|未提供|缺少|没有|暂无|不包括|未测|无|待核|\b(?:not?|without|missing|unknown)\b",
            entry) for entry in selected)
        if re.search(intent, request) and not advertised:
            notes.append(f"SCOPE_{key} 所选目录未明确标出{label}所需证据。{question}")
    if notes:
        notes.append("SCOPE_ONLY 目录措辞可能未覆盖实际内容。只核对可辨性，不改已锁问题，不据此给分类或通过。")
    return notes
