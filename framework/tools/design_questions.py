"""Source-first design questions. A match is a review candidate only."""
from datetime import date
from pathlib import Path
import re

import review_cycle as rc
from research_trace import FIRST, initial, cited, require
from decision_review import TASKS

BRIEF = """
设计问题核对。首稿与原始资料视角隔离。后者从用途、工况、载荷、失效路径和接口倒推
单个能改变设计的可验证问题，按 framework/docs/design-questions.md 填 case/design.tsv。
首稿封存后读 design-first.tsv，与实际输出核对。无清单或证据时仅相关项待查。NO_TRANSFER。
"""
PRECISION = (r"公差|形位|位置度|垂直度|平面度|同轴度|粗糙度|未注尺寸|极限偏差|配合等级|配合间隙|量规|"
             r"螺纹精度|配合代号|toleranc|geometric control|surface finish|dimensional inspection|"
             r"(?<![a-z])IT\d{1,2}\b|[Hh]\d{1,2}/[a-z]\d{1,2}|"
             r"±\s*\d+(?:\.\d+)?\s*(?:mm|μm|µm|毫米|微米)|"
             r"(?:孔径|尺寸|直径|轴径|[Ø⌀Φ])\s*\d+(?:\.\d+)?\s*±\s*\d")
TOL_BRIEF = """
精度取值先核受控原图、合同及强制条件，再查产品标准正文、引用版次及例外，区分要求和推荐。
按材料、工况及成形方式查通用表，另验极限组合和量测。按特征提出 precision 问题。
首稿封存后按 design-questions.md 交 tolerance.tsv，引用前与交付前分别跑 standards。
"""
# Hypotheses, never component names, values or acceptance limits.
CUES = (
    ("precision", PRECISION, "哪项专注或产品条款适用，配对件在极限与测量误差下还能满足功能吗？"),
    ("duty", r"工况|载荷|压力|承压|承载|转矩|受力|支承|载重|\bload", "哪种载荷组合决定传力路径和局部失效？"),
    ("environment", r"温度|海水|腐蚀|介质|温升|冷热|temperature", "环境、温度和材料状态能否改变允许范围或尺寸？"),
    ("interface", r"配合|接口|连接|装配|轴承|紧固|联接|assembly|bearing", "两侧基准、约束方向与装拆顺序是否相容？"),
    ("stock", r"毛坯|铸造|锻造|成形|机加工|加工余量|casting", "去除材料和制造偏差叠加后还剩多少有效截面？"),
    ("failure", r"失效|断裂|松动|疲劳|泄漏|破坏|磨损|failure", "哪一反例会推翻寿命或安全判断？"),
)
SCOPE = "feature quantity unit datum revision state material"
QUESTIONS = "id topic anchor question " + SCOPE + " control basis norm edition clause target method deliverable owner"
RESULTS = "id " + SCOPE + " value norm edition clause source sha256 line status next"
REPORT = "id topic question feature quantity unit datum target value needs evidence findings next owner boundary"
UNKNOWN = {"-", "?", "未知", "待核", "待定", "UNKNOWN", "TBD"}
BASES = {"STANDARD", "DERIVED", "TEST", "PROCESS", "INPUT", "EXCLUDED"}


def prompts(raw):
    """Look only at allowed source bytes, never graph, output, or case history."""
    yield "function", "本次用途要维持什么功能，哪些约束不可改变，怎样推翻候选？"
    for topic, pattern, question in CUES:
        match = re.search(pattern, raw, re.I)
        if match:
            yield topic, match.group() + " · " + question


def evidence(folder, result):
    name = result["source"]
    root = folder / "verification"
    p = root / name
    if (Path(name).name != name or root.is_symlink() or p.is_symlink() or
            not p.is_file() or not result["line"].isdigit() or
            p.stat().st_size > 16*1024*1024 or rc.digest(p) != result["sha256"]):
        return False
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    i = int(result["line"])
    if not 1 <= i <= len(lines):
        return False
    # An exact location and literal are necessary, not sufficient for semantics.
    value = result["value"]
    if value in UNKNOWN:
        return False
    line = lines[i-1]
    # A sign or exponent belongs to its number, even with a spaced typographic minus.
    number = r"[+−±-]?\s*(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
    if re.fullmatch(number, value):
        def literal(text):
            return re.sub(r"\s+", "", text).replace("−", "-")
        tokens = re.findall(r"(?<![\d.])" + number + r"(?![\d.])", line)
        return any(literal(token) == literal(value) for token in tokens)
    return bool(re.search(r"(?<![0-9.])" + re.escape(value) + r"(?![0-9.])", line))


def check(folder, q, r, norms, on):
    if not r:
        return ["MISSING_OUTPUT"]
    issues = []
    for name in SCOPE.split():
        if q[name] in UNKNOWN or r[name] in UNKNOWN:
            issues.append("UNKNOWN_" + name.upper())
        elif q[name] != r[name]:
            issues.append("WRONG_" + name.upper())
    if q["target"] not in UNKNOWN and q["target"] != r["value"]:
        issues.append("VALUE_MISMATCH")
    if not evidence(folder, r):
        issues.append("CHECK_ORIGINAL")
    if q["basis"] == "STANDARD":
        norm = norms.get(q["norm"])
        if not norm:
            issues.append("NO_STANDARD")
        else:
            _, gaps = rc.standard(norm, on=on)
            issues.extend(gaps)
            if norm["use"] == "CONTEXT" or q["id"] not in rc.ids(norm["affected"]):
                issues.append("OUT_OF_SCOPE")
            if norm["edition"] != q["edition"] or norm["locator"] != q["clause"]:
                issues.append("CHECK_CITATION")
    elif any(q[n] != "-" for n in ("norm", "edition", "clause")):
        issues.append("CHECK_BASIS")
    for name in ("norm", "edition", "clause"):
        if q[name] != r[name]:
            issues.append("WRONG_" + name.upper())
    if r["status"] not in {"DOCUMENTED", "REUSE", "EXCLUDED"}:
        issues.append("HOLD")
    if (q["basis"] == "EXCLUDED") != (r["status"] == "EXCLUDED"):
        issues.append("CHECK_EXCLUSION")
    return issues


TOLERANCE = "id revision control product ref choice rationale stack inspection"
TOL_FILE = "tolerance.tsv"


def precision(q):
    return ("precision" in rc.ids(q["topic"]) or
            bool(re.search(PRECISION, " ".join(q[k] for k in
                           ("question", "feature", "quantity", "target")), re.I)))


def tolerance_checks(raw, questions, rows, norms, on, *, handoff):
    """Check product-specific precedence before a general table can be used."""
    findings = {}
    keys = {key for key,q in questions.items() if precision(q)}
    if re.search(PRECISION, raw, re.I) and not keys:
        findings["?precision"] = ["MISSING_PRECISION_QUESTION"]
    for key in sorted(rows.keys() - keys):
        findings[key] = ["UNKNOWN_PRECISION_QUESTION"]
    for key in sorted(keys):
        q, row = questions[key], rows.get(key)
        gaps = findings[key] = []
        if not row:
            gaps.append("MISSING_PRECISION_BASIS")
            continue
        if row["revision"] != q["revision"] or row["revision"] in UNKNOWN:
            gaps.append("CHECK_PRECISION_REVISION")
        if row["control"] in UNKNOWN or q["control"] not in {"FIXED","VARIABLE"}:
            gaps.append("CHECK_CONTROLLED_INPUT")
        product, choice = row["product"], row["choice"]
        if product not in {"REQUIRED","DEFAULT","RECOMMENDED","EXCLUDED","NO_MATCH"}:
            gaps.append("CHECK_PRODUCT_RULE")
        if choice not in {"INPUT","PRODUCT","GENERAL","DERIVED","EXCLUDED"}:
            gaps.append("UNRESOLVED_CHOICE")
        if any(q[k] in UNKNOWN for k in SCOPE.split()):
            gaps.append("MISSING_PRECISION_SCOPE")
        if row["rationale"] in UNKNOWN:
            gaps.append("MISSING_RATIONALE")
        if (choice == "INPUT" and q["basis"] != "INPUT") or (
                choice == "EXCLUDED") != (q["basis"] == "EXCLUDED"):
            gaps.append("CHECK_PRECISION_BASIS")
        if q["control"] == "FIXED" and (q["target"] in UNKNOWN or (choice != "INPUT" and q["basis"] == "INPUT")):
            gaps.append("CHECK_FIXED_VALUE")
        if choice == "DERIVED" and q["basis"] not in {"DERIVED","TEST","PROCESS"}:
            gaps.append("CHECK_PRECISION_BASIS")
        if product == "REQUIRED" and choice not in {"OPEN","PRODUCT"}:
            gaps.append("RESOLVE_PRODUCT_CONFLICT")
        if product == "DEFAULT" and choice not in {"OPEN","PRODUCT"} and (
                choice != "INPUT" or q["control"] != "FIXED" or q["target"] in UNKNOWN):
            gaps.append("CHECK_SPECIAL_REQUIREMENT")
        if product in {"EXCLUDED","NO_MATCH"} and choice == "PRODUCT":
            gaps.append("PRODUCT_NOT_APPLICABLE")
        if choice in {"PRODUCT","GENERAL"} and q["basis"] != "STANDARD":
            gaps.append("CHECK_PRECISION_BASIS")
        if choice == "PRODUCT" and q["norm"] != row["ref"]:
            gaps.append("WRONG_PRODUCT_CLAUSE")
        if choice == "GENERAL" and row["ref"] in norms and q["norm"] in norms:
            def identity(key):
                return tuple(re.sub(r"\s+", "", norms[key][k]).casefold()
                             for k in ("code", "edition", "locator"))
            if identity(row["ref"]) == identity(q["norm"]):
                gaps.append("CHECK_GENERAL_SOURCE")
        if product == "NO_MATCH" and (row["ref"] != "-" or row["rationale"] in UNKNOWN):
            gaps.append("CHECK_PRODUCT_SEARCH")
        # An excluded product scope must itself be read. A catalog is not proof.
        references = []
        if product != "NO_MATCH":
            references.append((row["ref"], product == "EXCLUDED"))
        if q["basis"] == "STANDARD":
            references.append((q["norm"], False))
        for ref, excluded in dict.fromkeys(references):
            n = norms.get(ref)
            if not n:
                gaps.append("NO_PRECISION_SOURCE")
                continue
            if any(n[field].upper() in UNKNOWN for field in ("code", "edition", "locator")):
                gaps.append("CHECK_PRECISION_SOURCE")
            if not excluded and n["binding"].upper() in UNKNOWN:
                gaps.append("CONFIRM_CONTRACT")
            current, problems = rc.standard(n, on=on)
            gaps.extend(problems)
            if current != "CURRENT" or n["text"] != "READ" or key not in rc.ids(n["affected"]):
                gaps.append("CHECK_PRECISION_SOURCE")
            if excluded:
                if n["application"] != "EXCLUDED":
                    gaps.append("CHECK_EXCLUSION")
            elif n["use"] == "CONTEXT" or n["application"] != "IN_SCOPE":
                gaps.append("UNCONFIRMED_APPLICATION")
            if ref == q["norm"] and (n["edition"], n["locator"]) != (q["edition"], q["clause"]):
                gaps.append("CHECK_CITATION")
        if handoff and choice != "EXCLUDED":
            if row["stack"] in UNKNOWN:
                gaps.append("CHECK_LIMIT_STACK")
            if row["inspection"] in UNKNOWN:
                gaps.append("CHECK_MEASUREMENT")
    return {k: list(dict.fromkeys(v)) for k,v in findings.items()}


def report(folder, stage, on):
    case = folder / "case"
    raw = (case / "main.md").read_text()
    def read(name, schema):
        path = case / name
        require(not path.is_symlink(), "REDIRECTED_FILE " + name)
        return rc.table(path, schema) if path.exists() else {}
    qs = read("design.tsv", QUESTIONS)
    later = stage != "first"
    results = read("design-results.tsv", RESULTS) if later else {}
    norms = read("standards.tsv", rc.NORMS) if later else {}
    limits = tolerance_checks(raw, qs, read(TOL_FILE, TOLERANCE), norms, on,
                              handoff=stage=="update") if later else {}
    nodes = initial((case / "first.tsv").read_text(), raw)
    tasks = read("tasks.tsv", TASKS)
    checks = {k for k,(kind,_) in nodes.items() if kind in {"risk","link","check"}}
    rows = [REPORT.split()]
    blocked = set()
    relevant = checks | qs.keys() | tasks.keys() | results.keys()
    for key in dict.fromkeys([*nodes, *qs, *tasks, *results]):
        parents = nodes.get(key, ("", []))[1]
        upstream = [p for p in parents if p in blocked]
        if upstream:
            blocked.add(key)
        if key not in relevant:
            continue
        q = qs.get(key, {})
        r = results.get(key, {})
        flags = []
        if q:
            require(q["basis"] in BASES and q["control"] in {"FIXED", "VARIABLE", "OPEN"}
                    and cited(q["anchor"], raw), "BAD_DESIGN_REQUIREMENT " + key)
            if any(q[k] in UNKNOWN for k in ("method","deliverable","owner","question")):
                flags.append("INCOMPLETE_PLAN")
            if q["control"] == "OPEN" or (q["control"] == "FIXED" and q["target"] in UNKNOWN):
                flags.append("CHECK_CONSTRAINT")
            if later:
                flags += check(folder, q, r, norms, on)
                flags.extend(f for f in limits.get(key, ()) if f not in flags)
        else:
            flags.append("UNPLANNED_OUTPUT" if r else "NO_SOURCE_QUESTION")
        if key not in checks:
            flags.append("MISSING_BRANCH")
        if key not in tasks:
            flags.append("MISSING_TASK")
        if upstream:
            flags.append("CHECK_UPSTREAM=" + ",".join(upstream))
        if flags:
            blocked.add(key)
        finding = ";".join(flags) or ("PLANNED" if not later else r["status"] + "_FOR_REVIEW")
        source = r.get("source","-") + "#" + r.get("line","-") if r else "-"
        rows.append([key, *[q.get(k, "-") for k in "topic question feature quantity unit datum target".split()],
                     r.get("value","-"), ",".join(parents) or "-", source, finding, r.get("next",q.get("method","补源项")),
                     q.get("owner","-"), "NO_TRANSFER"])
    topics = {t for q in qs.values() for t in rc.ids(q["topic"])}
    if any(precision(q) for q in qs.values()):
        topics.add("precision")
    for key in sorted(limits.keys() - qs.keys() - {"?precision"}):
        rows.append([key, "precision", "无对应精度问题", *(["-"]*8),
                     ";".join(limits[key]), "核对原问题号", "-", "NO_TRANSFER"])
    for topic, question in prompts(raw):
        if topic not in topics:
            rows.append(["?"+topic, topic, question, *(["-"]*8), "CHECK_INTAKE",
                         "核适用性，必要时补题", "-", "NO_TRANSFER"])
    return "".join("\t".join(row)+"\n" for row in rows)


def receipt(folder, stage, *, verify=False):
    path = folder / ("design-" + stage + ".tsv")
    stamp = folder / ("design-" + stage + ".date")
    require(not path.is_symlink() and not stamp.is_symlink(), "REDIRECTED_DESIGN")
    on = date.fromisoformat(stamp.read_text().strip()) if verify else date.today()
    body = report(folder, stage, on)
    if verify:
        require(body == path.read_text(), "DESIGN_DRIFT " + stage)
    else:
        with path.open("x") as f:
            f.write(body)
        with stamp.open("x") as f:
            f.write(on.isoformat()+"\n")
    pending = [line.split("\t")[0] for line in body.splitlines()[1:]
               if line.split("\t")[11] not in {"PLANNED", "REUSE_FOR_REVIEW", "DOCUMENTED_FOR_REVIEW", "EXCLUDED_FOR_REVIEW"}]
    print("DESIGN_QUESTIONS", stage, path, "CHECK", ",".join(pending) or "-", "NO_TRANSFER")
