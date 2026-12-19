"""Read-only check of staged, qualitative investigations.

The caller pins a manifest of this stage's evidence. Author format checks are
deliberately separate and never return screening advice, a score or an approval.
"""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import re
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))
import path_questions as coverage
import research_trace as trace
import transition_review
import feature_questions
import research_probes
import interface_questions
from research_trace import require, table

FIRST = "id\tkind\tneeds\tref\tclaim"
TARGET = "id\tref\tpremise"
CHALLENGE = "id\tstatus\tref\tobjection"
UPDATE = "id\taction\tref\treason"
STAGES = {
    "A": ("note.md",),
    "B": ("study.md", "focus.tsv", "links.tsv"),
    "C": ("first.tsv",),
    "target": ("first.tsv", "target.tsv"),
    "challenge": ("first.tsv", "target.tsv", "later.md", "challenge.tsv"),
    "update": ("first.tsv", "target.tsv", "later.md", "challenge.tsv", "update.tsv"),
    "contrast": ("later.md", "contrast.md"),
}
REF = re.compile(r"\[([EL][0-9]{2,3})\]")
MEMBER = re.compile(r"\[@([^]\s]+)\]")
NUM = r"[零〇一二三四五六七八九十百千万亿两半壹贰叁肆伍陆柒捌玖拾廿]+"
MEASURE_WORDS = re.compile(
    NUM + r"(?:点" + NUM + r")?\s*(?:毫米|厘米|微米|纳米|米每秒|牛顿|兆帕|千帕|摄氏度|千克|毫升|毫秒|"
    r"分钟|小时|转每分|弧度|英寸|英尺|倍|成半|%|(?:[a-zμ°]+)\b|"
    r"千牛|牛米|牛·米|牛|帕|巴|度|米|秒|公斤|吨|瓦|赫兹|升每|克每|千瓦)"
    r"|(?:设为|等于|数值为|取值|取为|为|增到|降到|大于|小于|约为|限于|[=<>±])\s*"
    r"[负正]?" + NUM + r"(?:点" + NUM + r")?(?=\s|$|[，。！？、,.!?])"
    r"|" + NUM + r"点" + NUM + r"|百分之|千分之"
    r"|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|"
    r"hundred|thousand|half)\s+"
    r"(?:mm|μm|um|cm|m|k?n|mpa|kpa|pa|bar|degrees?|seconds?|rpm|watts?|"
    r"(?:milli|micro|centi)?met(?:er|re)s?|(?:kilo)?newtons?|(?:kilo|mega)?pascals?)\b",
    re.IGNORECASE,
)


def facts(text, prefix):
    result = {}
    for line in text.splitlines():
        match = re.match(r"^(" + prefix + r"[0-9]{2,3}) +\S", line)
        if match:
            code = match[1]
            require(code not in result and "\t" not in line, "AMBIGUOUS_SOURCE_LINE")
            result[code] = line
    require(result, "NO_SOURCE_LINES")
    return result


def qualitative(text, refs, members, *, cite=None):
    require(text.strip(), "EMPTY_CLAIM")
    codes = REF.findall(text)
    require(all(code in refs for code in codes), "UNAVAILABLE_REFERENCE")
    require(all(m in members for m in MEMBER.findall(text)), "UNKNOWN_MEMBER_ID")
    if cite:
        require(any(code.startswith(cite) for code in codes), "MISSING_CITATION_" + cite)
    raw = MEMBER.sub("", REF.sub("", text))
    residual = unicodedata.normalize("NFKC", raw)
    require(not any(c.isdigit() or unicodedata.category(c) in {"No", "Nl", "Cf"} for c in raw + residual)
            and not MEASURE_WORDS.search(residual), "QUANTITATIVE_TEXT_REVIEW")
    require(not re.search(r"\[[eElL@]", residual), "MALFORMED_CITATION")
    require(any(c.isalpha() for c in residual), "MISSING_QUALITATIVE_CLAIM")


def reference(code, refs):
    require(code in refs, "UNKNOWN_SOURCE_CODE")
    return refs[code]


def check_label(label, members):
    if label in members or label == "-":
        return
    value = unicodedata.normalize("NFKC", label)
    require(not any(c.isdigit() or unicodedata.category(c) in {"No", "Nl", "Cf"} for c in label + value)
            and not MEASURE_WORDS.search(value), "NUMERIC_LABEL")


def package(folder, stage, manifest=None, digest=None, *, extra_files=()):
    expected = {}
    if manifest:
        data = manifest.read_bytes()
        require(sha256(data).hexdigest() == digest, "UNTRUSTED_MANIFEST")
        for row in data.decode().splitlines():
            token, sep, name = row.partition("  ")
            require(sep and re.fullmatch("[a-f0-9]{64}", token)
                    and name not in expected, "BAD_MANIFEST")
            expected[name] = token
    names = ["main.md", *STAGES[stage], *extra_files]
    for extra in ("parts.tsv", "sections.tsv", "dimensions.csv"):
        exists = (folder / extra).exists()
        if manifest:
            require((extra in expected) == exists, "UNLOCKED_GEOMETRY_TABLE")
        if exists:
            names.append(extra)
    if manifest:
        require(set(names) == set(expected), "UNEXPECTED_OR_MISSING_INPUT")
    inputs = {}
    for name in names:
        p = folder / name
        require(not p.is_symlink() and p.is_file(), "MISSING_OR_LINKED_" + name)
        raw = p.read_bytes()
        require(not manifest or sha256(raw).hexdigest() == expected.get(name),
                "CHANGED_" + name)
        inputs[name] = raw.decode("utf-8")
    return inputs


def proposal(raw, main, refs, members):
    """Expand an approved source id to the complete original line, never a new number."""
    expanded = [trace.FIRST]
    for key, kind, needs, ref, claim in table(raw, FIRST):
        require(re.fullmatch("[a-zA-Z][a-zA-Z_]*", key), "USE_ALPHA_NODE_IDS")
        qualitative(claim, refs, members)
        original = "-" if ref == "-" else reference(ref, refs)
        expanded.append("\t".join([key, kind, needs, original, claim]))
    return trace.initial("\n".join(expanded), main)


def one_row(raw, header):
    rows = list(table(raw, header))
    require(len(rows) == 1, "NEED_ONE_ROW")
    return rows[0]


def target_node(nodes, target, refs, members):
    key, src, premise = one_row(target, TARGET)
    pick = next(k for k, (kind, _) in nodes.items() if kind == "pick")
    ancestors = set(nodes[pick][1])
    for item in reversed(nodes):
        if item in ancestors:
            ancestors.update(nodes[item][1])
    require(key in ancestors, "NOT_A_PICK_PREMISE")
    reference(src, refs)
    qualitative(premise, refs, members)
    return key


def evaluate(stage, data, *, screen=False):
    main, parts = data["main.md"], data.get("parts.tsv")
    early = facts(main, "E")
    members = {cols[3] for cols in table(parts, coverage.PARTS)} if parts else set()
    if stage == "A":
        qualitative(data["note.md"], early, members, cite="E")
        return []
    if stage == "B":
        qualitative(data["study.md"], early, members, cite="E")
        focus, links = data["focus.tsv"], data["links.tsv"]
        mode, roles, _, _, graphs = coverage.parse(focus, links, early)
        qualitative(one_row(focus, coverage.FOCUS)[-1], early, members)
        if mode == "boxes":
            require(set(roles) <= members, "NEED_ROLES_FROM_TABLE")
        for label in (*roles, *graphs):
            check_label(label, members)
        if graphs:
            for _, a, b, _, _, text in table(links, coverage.LINKS):
                for label in (a, b):
                    check_label(label, members)
                qualitative(text, early, members)
        if not screen:
            return []
        result = coverage.screen(focus, links, early, parts)
        if mode != "unknown":
            result.extend(interface_questions.prompts(links, early))
        result.extend(research_probes.prompts(focus, links, early))
        if mode != "unknown":
            sections = ()
            if "sections.tsv" in data:
                passage, sections = transition_review.parse(data["sections.tsv"], early)
                vertices = {v for edges in graphs.values() for e in edges for v in (e.start, e.end)}
                result.extend(transition_review.questions(passage, sections, vertices))
            if "dimensions.csv" in data:
                result.extend(feature_questions.scan(data["dimensions.csv"], sections))
        return result
    if stage == "contrast":
        later = facts(data["later.md"], "L")
        qualitative(data["contrast.md"], early | later, members, cite="L")
        return []
    nodes = proposal(data["first.tsv"], main, early, members)
    if stage == "C":
        return []
    target = target_node(nodes, data["target.tsv"], early, members)
    if stage == "target":
        return []
    delayed = data["later.md"]
    late = facts(delayed, "L")
    refs = early | late
    key, status, src, objection = one_row(data["challenge.tsv"], CHALLENGE)
    require(key == target and status in {"tested", "untested"}, "TARGET_OR_STATUS_CHANGED")
    qualitative(objection, refs, members)
    raw = trace.CHALLENGE + "\n" + "\t".join(["self", key, reference(src, late), objection])
    targets = trace.objections(raw, "self", nodes, delayed)
    advice = ["DECLARED_" + status.upper() + " SEMANTIC_REVIEW_REQUIRED"]
    if status == "untested":
        downstream = [k for k, _, _, roots, _, _ in trace.impacts(nodes, targets, {})
                      if roots != "-"]
        advice.append("EVIDENCE_PENDING " + ",".join(downstream) +
                      " 目标前提未检验。列出需要复核的依赖，修改决定不能证明反例成立。")
    if stage == "challenge":
        return advice
    expanded = [trace.UPDATE]
    for key, action, src, reason in table(data["update.tsv"], UPDATE):
        if key == target:
            require(src in late, "CHALLENGED_PREMISE_NEEDS_NEW_SOURCE")
        if action != "keep":
            require(src in late or any(r in late for r in REF.findall(reason)),
                    "REVIEW_REQUIRES_LOCAL_NEW_EVIDENCE_OR_SCOPE_LIMIT")
        qualitative(reason, refs, members)
        expanded.append("\t".join([key, action, reference(src, refs), reason]))
    actions = trace.decisions("\n".join(expanded), nodes, main, delayed)
    rows = trace.impacts(nodes, targets, actions)
    require(not any(row[-1] == "STALE_KEEP" for row in rows), "STALE_KEEP")
    return [*advice,
            "id\tkind\tneeds\treopen_roots\taction\taudit", *["\t".join(row) for row in rows]]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--stage", choices=STAGES, required=True)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--digest")
    p.add_argument("--check", action="store_true", help="Untrusted author-side format check")
    p.add_argument("--screen", action="store_true", help="Questions from sealed B only")
    args = p.parse_args()
    try:
        require((args.check and not args.manifest and not args.digest and not args.screen)
                or (not args.check and args.manifest and args.digest), "PIN_MANIFEST_OR_CHECK_ONLY")
        require(not args.screen or args.stage == "B", "SCREEN_SEALED_B_ONLY")
        files = package(args.folder, args.stage, args.manifest, args.digest)
        output = evaluate(args.stage, files, screen=args.screen)
    except (OSError, ValueError, csv.Error) as error:
        print("BLOCKED", error, file=sys.stderr)
        return 2
    if args.check:
        print("FORMAT_ONLY. No semantic verdict. HOLD.")
    else:
        print("RESEARCH ONLY. SEMANTIC_REVIEW_REQUIRED. PRODUCT HOLD.")
        for line in output:
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
