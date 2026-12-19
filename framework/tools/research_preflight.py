"""Local, answer-key-free editor checks before a qualitative research submission.

Read only the public material and the author's draft. No proposed replacement,
no access to later evidence and no automatic resubmission. A clean result does
not validate scientific meaning, permissions, or numbers without explicit units.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research_trace import FIRST, ID, cited, initial, table


# Keep the complete literal. Never turn the suffix of a grouped number or
# the numerator of a compound unit into an independent engineering quote.
NUMBER_START = r"(?<![A-Za-z0-9_.+\-−])(?<!\d,)(?<!\d，)(?<!\d')(?<!\d’)"
UNIT_END = (r"(?![A-Za-z0-9²³⁰¹⁴-⁹⁻⁺μµ]|[ \u00a0]*[/／·⋅^*×÷]|"
            r"[ \u00a0]+[a-zA-Zμµ]+(?:[⁻⁺]|\^[+\-−]))")
_S = r"[ \u00a0\u202f\u2009]*"
_NUMBER = (r"(?:[+\-−]" + _S + r")?(?:\d+(?:[,，'’]\d+|[ \u00a0\u202f\u2009]\d{3})*"
           r"(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
_BASE = (r"(?:Imperial gal|US gpm|kPa|MPa|GPa|Pa|bar|mm|cm|km|nm|[μµ]m|mL|ml|mg|kg|"
         r"[μµ]g|kN|Nm|N m|deg|rad|°C|℃|°|%|rpm|kHz|Hz|ms|min|kW|[mgNLKshAVW]|"
         r"毫米|厘米|毫升|千克|克|牛|秒)")
_POWER = r"(?:[⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹]+|\^[+\-−]?\d+|[23])?"
_JOIN = (r"(?:" + _S + r"[/／·⋅*×÷]" + _S + r"|[ \u00a0]+(?=[a-zA-Zμµ]+(?:[⁻⁺]|\^[+\-−])))")
MEASURE = re.compile(NUMBER_START + "(" + _NUMBER + ")" + _S +
                     "(" + _BASE + _POWER + "(?:" + _JOIN + r"[a-zA-Zμµ°]+" + _POWER + ")*)" + UNIT_END)


# Width-only folding of labels preserves powers, subscripts and exact quote offsets.
REV = set("revision version rev 版本 版次 修订版 修订号 版本号 版号".split())
_CODE = r"[a-z0-9]+(?:[.\-][a-z0-9]+)*"
_REVISION = re.compile(
    rf"(?<![a-z0-9])(?:([rv]-?\d+[a-z0-9]*(?:[.\-][a-z0-9]+)*|{_CODE}(?=\s*(?:修订)?版(?![本次号])))"
    rf"|(?:版本号?|版次|版号|修订(?:版号?|号)?|rev(?:ision)?\.?|version)\s*(?:为|:|=)?\s*({_CODE}))"
    r"(?![a-z0-9])", re.I)
WIDTH = {i: i-0xfee0 for i in range(0xff01,0xff5f)}
WIDTH.update(str.maketrans("−µ", "-μ"))

# Small, explicit vocabulary for rejecting conflicting quantities. Prefer
# compound names. An unrecognized name never substantiates a named claim.
_TOPICS = {
    "inlet_pressure": "进口压力|入口压力|inlet[_ -]*pressure",
    "outlet_pressure": "出口压力|outlet[_ -]*pressure",
    "pressure_drop": "压力差|压差|压降|pressure[_ -]*(?:drop|difference)",
    "pressure": "压力|pressure", "stress": "应力|stress",
    "inner_diameter": "内径|孔径|inner[_ -]*diameter", "outer_diameter": "外径|outer[_ -]*diameter",
    "diameter": "直径|管径|diameter", "radius": "半径|radius",
    "thickness": "厚度|壁厚|thickness", "width": "宽度|净宽|槽宽|width",
    "length": "长度|length", "height": "高度|height", "depth": "深度|孔深|槽深|depth",
    "clearance": "间隙|clearance", "position": "位置|坐标|position|coordinate",
    "displacement": "位移|displacement", "increment": "步距|间距|增量|increment|pitch",
    "torque": "扭矩|转矩|力矩|torque", "moment": "弯矩|bending[_ -]*moment",
    "tension": "张力|拉力|tension", "thrust": "推力|thrust", "force": "合力|轴力|force",
    "temperature_rise": "温升|temperature[_ -]*rise", "temperature": "温度|temp(?:erature)?", "speed": "速度|speed|velocity",
    "flow": "流量|flow", "voltage": "电压|voltage", "current": "电流|current",
}
_TOPIC = re.compile("|".join(f"(?P<{k}>{v})" for k, v in _TOPICS.items()), re.I)
_CLAUSE = re.compile(r"[。！？；;!?，,](?!\d)|(?<!\d)(?<!rev)\.(?=\s|$)|$", re.I)


def unique(values):
    found = set(values) - {"-"}
    return "?" if len(found) > 1 else next(iter(found), "-")


def subject(text):
    return unique(m.lastgroup for m in _TOPIC.finditer(text.translate(WIDTH)))


def revision(text):
    plain = text.translate(WIDTH).casefold()
    tag = unique(a or b for a, b in _REVISION.findall(plain))
    if tag == "-" and re.search(r"[旧新原前后现本各]版|第[一二三四五六七八九十]+版|版本|版次|修订|版号", plain):
        return "?"
    return tag


def row_revision(fields):
    values = [v.translate(WIDTH).strip().casefold() for k,v in fields
              if k.translate(WIDTH).strip().casefold() in REV]
    if not values:
        return "-"
    if len(values) != 1 or values[0] in {"na","unknown","none","null","nan"}:
        return "?"
    value = values[0]
    if re.fullmatch(_CODE, value):
        return value
    tag = revision(value)
    return tag if tag != "-" else "?"


def scoped_values(text, anchor="-", *, source=False):
    """Keep exact line/character indices. Scope does not cross files or TSV rows."""
    current, headers = revision(anchor), None
    for n, line in enumerate(text.splitlines(), 1):
        if source and re.fullmatch(r"附件 \d+　.+　SHA256 [a-f0-9]{64}", line):
            current, headers = "-", None
            continue
        if "\t" in line:
            cells = line.lstrip("\ufeff").split("\t")
            if headers is None and not MEASURE.search(line):
                headers = cells
                continue
            valid = (headers is not None and len(cells) == len(headers) and
                     len({k.translate(WIDTH).strip().casefold() for k in headers}) == len(headers))
            rev = row_revision(zip(headers, cells)) if valid else "?"
            for hit in MEASURE.finditer(line):
                i = line.count("\t", 0, hit.start())
                topic = unique([subject(headers[i]), subject(cells[i])]) if valid else "?"
                yield n, hit, (unique([rev, revision(cells[i])]), topic)
            continue
        headers = None
        start = 0
        for end in _CLAUSE.finditer(line):
            part = line[start:end.start()]
            tag = revision(part)
            if tag != "-":
                current = tag
            topic = subject(part)
            for hit in MEASURE.finditer(line, start, end.start()):
                yield n, hit, (current, topic)
            start = end.end()


def scope_issue(wanted, actual):
    if "?" in wanted or "?" in actual:
        return "AMBIGUOUS_SCOPE"
    for dimension, need, got in zip(("REVISION", "QUANTITY"), wanted, actual):
        if need != "-" and need != got:
            return ("UNKNOWN_" if got == "-" else "OTHER_") + dimension
    return ""


def source_index(source):
    known = defaultdict(set)
    for _, hit, scope in scoped_values(source, source=True):
        known[hit.groups()].add(scope)
    return known


def unsupported(known, text, anchor="-"):
    for n, hit, scope in scoped_values(text, anchor):
        matches = [s for s in known.get(hit.groups(), ()) if not scope_issue(scope, s)]
        if len(matches) != 1:
            yield n, hit, scope


def warnings(source, text, is_first):
    findings = []
    known = source_index(source)
    if not is_first:
        return [("line_" + str(n), "UNSOURCED_QUANTITY")
                for n in dict.fromkeys(n for n, _, _ in unsupported(known, text))]
    try:
        rows = list(table(text, FIRST))
    except ValueError as exc:
        return [("paper", str(exc))]
    roles = Counter(row[1] for row in rows)
    if roles["base"] != 1:
        findings.append(("paper", "ONE_BASELINE_REQUIRED"))
    for i, (key, _, _, anchor, claim) in enumerate(rows, 1):
        node = key if ID.fullmatch(key) else "row_" + str(i)
        if anchor != "-" and not cited(anchor, source):
            findings.append((node, "SHORT_ANCHOR" if anchor in source else "NONVERBATIM_ANCHOR"))
        if any(unsupported(known, claim, anchor)):
            findings.append((node, "UNSOURCED_QUANTITY"))
    try:
        initial(text, source)
    except ValueError:
        findings.append(("paper", "STRUCTURE_NOT_READY"))
    return findings


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--draft", type=Path, required=True)
    p.add_argument("--format", choices=("first", "prose"), required=True)
    args = p.parse_args()
    try:
        flags = warnings(args.source.read_text(encoding="utf-8"),
                         args.draft.read_text(encoding="utf-8"), args.format == "first")
    except (OSError, UnicodeError):
        print("BLOCKED_INPUT", file=sys.stderr)
        return 2
    for flag in flags:
        print(*flag, sep="\t", file=sys.stderr)
    if flags:
        return 1
    print("NO_FORMAT_WARNING. Independent semantic review required.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
