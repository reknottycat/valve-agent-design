"""Local WF-001 quantity checks. No transfer, disposition, or consultation.

Separate source tables and revisions. Physical semantics come from explicit
words or from a separately recorded author's mapping, never the curve shape.
"""
import csv
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from hashlib import sha256
from io import StringIO
import re
import unicodedata
from research_preflight import NUMBER_START, UNIT_END

VERSION = "quantity-v1.2"
MAPPING = ("source column axis groups kind unit origin_i origin origin_error error "
           "target tolerance total_target total_tolerance refs").split()
DEFINITIONS = ("source sha256 series column axis kind unit origin_i origin origin_error error "
               "target tolerance total_target total_tolerance lower upper refs basis notes").split()
POINTS = ("source series column row sample operator unit value error target tolerance "
          "deviation min_abs max_abs lower upper finding").split()
SUMMARY = ("source series column operator unit segment start end n mean min max last "
           "last_deviation outside overlap untested first_outside contrast").split()
BRIEF = """
若有有序测量，先核对原句、量纲、样序、对象、版次、工况、起点和误差界。
首次 record 后查看 quantity-auto-*.tsv，勿用原坐标的极差代替相邻量或累计偏差。
确需作者解释时在封存前提供 case/quantities.tsv，自动与作者映射分开。
补证原表在质疑前放 case/observations.tsv，可附 case/measurement-notes.md 原文。
按 WF-001 核查反例及缺证，在处置中引用来源、组和样序。结果不得传值或放行。
"""
NUMBER = r"[+\-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+\-]?[0-9]+)?"
AXIS = set(("step iteration sample_no sample_index sample_number seq sequence cycle cycle_no row_no ordinal_no event_index "
            "index ordinal n i point_no shot_no event_no 次序 序号 步序 步号 样序 样本序号 采样序号 "
            "采样号 次数 循环号 周次 次号 点号 顺序 编号次序 序次").split())
REV = set("revision version rev 版本 版次 修订版 修订号 版本号 版号".split())
GROUP = REV | set(("series condition group run run_id trial trial_id unit_id sample_id specimen specimen_id "
                   "object object_id part_id batch batch_id lot state case case_id device device_id "
                   "machine configuration config phase mode station channel 组 组别 分组 系列 工况 "
                   "试件 试件号 样本号 样件 样件号 样品 样品号 对象 试验号 试次 批次 批号 状态 "
                   "机号 编号 工位 条件 组号 通道 轮次 试验组 样品编号 样件编号 测次组 签号 split test_id run_no trial_no build specimen_no batch_no").split())
# No silent rescaling. A spelled-out unit can only match the same unit.
UNITS = ("mm cm m μm nm mm2 mm3 mm² mm³ m³/h mL L ml g kg mg μg N kN N·m N⋅m N*m Nm kPa MPa Pa bar "
         "deg rad ° °C K % s ms min h rpm Hz kHz A V W kW m/s mm/s L/min m3/h "
         "毫米 厘米 毫升 千克 克 牛 秒").split() + ["N m"]
SUFFIX = re.compile(r"(?:[_\s(\[]|(?<=[\u3400-\u9fff]))(" +
                    "|".join(re.escape(x) for x in sorted(UNITS, key=len, reverse=True)) +
                    r")[)\]]?$")
POS = (r"(?<![a-z])position|coordinate|cumulat|odometer|running_total|累计|累积|位置|坐标|"
       r"(?:距|到|相对|从|自)(?:第\s*0\s*(?:点|次|步)|起点|原点|零点|基点)|from (?:the )?(?:origin|start)")
INC = (r"increment|interval|per[_ -](?:step|cycle|event|shot)|pitch|spacing|step_length|"
       r"相邻|间隔|间距|增量|步距|单次|每次|每步|每循环|本次|本步|单步|单循环")
DIRECT = (r"direct|peak|maximum|minimum|pressure|force|temp|diameter|thickness|torque|flow|"
          r"voltage|speed|width|current|直接|峰值|最大值|最小值|压力|厚度|直径|扭矩|转矩|力矩|温度|张力|流量|速度|宽度")
ERROR = r"(?:读数|测量|示值|仪器|采样|绝对)?误差(?:绝对值)?(?:上界|上限|不超过|至多|界)|(?:读数|测量|示值|仪器)误差|error[_ -]?(?:bound|limit)|absolute error"
GOAL = r"指令|给定|目标|规定|要求|标称|额定|标准值|应为|公称|名义值|target|command|nominal|setpoint"
UNKNOWN = {"", "-", "?", "unknown", "none", "na", "n/a", "nan", "null", "未知", "不详"}


# Width variants only. NFKC would turn a power, subscript or circled digit into
# a different ordinary number, e.g. 10² -> 102.
WIDTH = {i: i-0xfee0 for i in range(0xff01,0xff5f)}
WIDTH.update(str.maketrans("−µ", "-μ"))
UNCERTAIN = re.compile(r"标准差|标准偏差|方差|均方|不确定度|置信|分位|概率|相对误差|σ|"
                       r"rms|std(?:dev)?|standard deviation|uncertainty|confidence|percentile", re.I)
BOUND = re.compile(r"上界|上限|不超过|至多|误差界|绝对误差|≤|<=|±|error[_ -]?(?:bound|limit)|absolute error", re.I)
LIMIT = re.compile(r"上限|下限|不得超过|不超过|不得大于|不低于|至少|至多|限值|"
                   r"大于|小于|低于|高于|[≤≥<>]|upper bound|lower bound|at most|at least",re.I)
FORCE = r"张力|推力|拉力|轴力|force|tension"
TORQUE = r"扭矩|转矩|力矩|torque"
SUBJECTS = ("直径|孔径|管径|diameter","厚度|thickness","宽度|净宽|width","压力|pressure",
            FORCE,"温度|temp",TORQUE,"速度|speed")
REVISION = re.compile(r"(?<![a-z0-9])((?:r|v)\d+(?:[.\-]\d+)?|[a-z0-9]+(?:[.\-][a-z0-9]+)*(?=\s*版))"
                      r"(?![a-z0-9])|(?:版本|版次|版号|修订号|\brev(?:ision)?\b|\bversion\b)"
                      r"\s*(?:为|:|=)?\s*([a-z0-9]+(?:[.\-][a-z0-9]+)*)", re.I)


def norm(text):
    return text.translate(WIDTH).strip()


def label(s):
    return re.sub(r"[\s-]+", "_", norm(s).casefold())


def unit(s):
    return {"Nm":"N·m", "N m":"N·m", "N*m":"N·m", "N⋅m":"N·m", "mm²":"mm2", "mm³":"mm3", "m³/h":"m3/h", "°": "deg", "毫米": "mm", "厘米": "cm", "毫升": "mL",
            "千克": "kg", "克": "g", "牛": "N", "秒": "s"}.get(norm(s), norm(s))


def num(x):
    s = norm(x)
    if len(s) > 36 or not re.fullmatch(NUMBER, s):
        raise ValueError("INVALID_OR_NONFINITE")
    n = Decimal(s)
    if not (-24 <= n.as_tuple().exponent <= 24 and -24 <= n.adjusted() <= 24):
        raise ValueError("NUMBER_OUT_OF_RANGE")
    return n


def fmt(x):
    if isinstance(x, Decimal):
        rendered = format(x, "f") if x else "0"
        return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered
    return "-" if x is None else str(x)


def printed(header, rows, origin):
    result = StringIO()
    writer = csv.writer(result, delimiter="\t", lineterminator="\n")
    writer.writerow([*header, "mapping", "method", "boundary"])
    for row in rows:
        writer.writerow([*(fmt(v) for v in row), origin, VERSION, "NO_TRANSFER"])
    return result.getvalue()


def evidence(text):
    """Keep exact line references. Tabular data and attachment hashes are not definitions."""
    return {str(i): line for i, line in enumerate(text.splitlines(), 1)
            if line.strip() and "\t" not in line and not line.startswith("附件 ") and len(line) <= 4096}


def read_table(data):
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("TABLE_LIMIT")
    body = data.decode("utf-8-sig")
    if any(unicodedata.category(c) in {"Cf", "Cc"} and c not in "\r\n\t" for c in body):
        raise ValueError("HIDDEN_CHARACTER")
    reader = csv.reader(StringIO(body, newline=""), delimiter="\t", strict=True)
    names = next(reader, [])
    if not names or len(names) > 64 or not all(s.strip() and s.isprintable() and len(s) <= 96 for s in names):
        raise ValueError("HEADER_FORMAT")
    if len({label(s) for s in names}) != len(names):
        raise ValueError("DUPLICATE_COLUMN")
    rows = []
    for line, values in enumerate(reader, 2):
        if line > 100001 or len(values) != len(names) or reader.line_num != line:
            raise ValueError("ROW_FORMAT_OR_LIMIT")
        rows.append(dict(zip(names, values)))
    if not rows:
        raise ValueError("NO_READINGS")
    if len(names) * len(rows) > 300000:
        raise ValueError("TABLE_CELL_LIMIT")
    return names, rows


def initial_unit(col):
    m = SUFFIX.search(norm(col))
    return unit(m[1]) if m else None


def text_kind(text):
    if re.search(POS, text, re.I):
        return "position"
    if re.search(DIRECT, text, re.I):
        return "direct"
    if re.search(INC, text, re.I):
        return "increment"
    return "unknown"


def scoped_lines(lines, scope, labels):
    """A rule for one revision, object or condition cannot be borrowed by another."""
    versions = {norm(v).casefold() for k, v in scope.items() if label(k) in REV}
    tags = {norm(v).casefold() for k, v in scope.items() if label(k) not in REV}
    result, notes, revs = {}, set(), set()
    for index, original in lines.items():
        text = norm(original).casefold()
        identified = {a or b for a,b in REVISION.findall(text)}
        if identified:  # The revision heading governs subsequent unlabelled lines.
            revs = identified
        if revs and versions != revs:
            notes.add("OTHER_REVISION_EXCLUDED")
            continue
        named = set(re.findall(r"(?:记录|样件|试验号|工况|批次|组别|series|condition|batch)\s*"
                               r"([a-z]+[0-9]+)(?![a-z0-9])", text))
        if tags and named and not named <= (tags | versions):
            notes.add("OTHER_OBJECT_EXCLUDED")
            continue
        if any(v not in tags and re.search(r"(?<![a-z0-9])"+re.escape(v)+r"(?![a-z0-9])", text)
               for v in labels):
            notes.add("OTHER_GROUP_EXCLUDED")
            continue
        result[index] = original
    if "OTHER_REVISION_EXCLUDED" in notes and not any(
            re.search(r"(?<![a-z0-9])"+re.escape(v)+r"(?![a-z0-9])", norm(line).casefold())
            for line in result.values() for v in versions):
        return {}, notes | {"REVISION_BASIS_MISSING"}
    return result, notes


def infer(col, columns, lines, *, declared=None):
    """Read unambiguous dimensions and local statements. Reject rival definitions."""
    u = initial_unit(col) or (declared or {}).get("unit")
    kind = text_kind(label(col))
    if kind == "unknown" and declared:
        kind = declared["kind"]
    subjects = {p for p in SUBJECTS if re.search(p,col,re.I)}
    facts = defaultdict(set)
    refs, notes = set(), set()
    if not u:
        return {"kind": "unknown", "unit": "-"}, [], {"UNIT_MISSING"}
    if (TORQUE in subjects and u in {"N","kN"}) or (FORCE in subjects and u == "N·m"):
        return {"kind": "unknown", "unit": u}, [], {"NAME_UNIT_CONFLICT"}
    unique = sum(initial_unit(k) == u for k in columns) == 1
    token = "(?:" + "|".join(re.escape(w) for w in UNITS if unit(w) == u) + ")" + UNIT_END
    if u == "N":
        token += r"(?!\s+m(?![A-Za-z]))"
    start = NUMBER_START + r"(?<!\d )(?<!\d\u202f)(?<!\d\u00a0)"
    scalar = re.compile(start + "(" + NUMBER + r")\s*" + token)
    pair = re.compile(start + "(" + NUMBER + r")\s*(?:[xX×*·]\s*[inINkK])?\s*(?:" +
                      token + r"\s*)?(?:±|\+/-)\s*(" + NUMBER + r")\s*" + token)
    for index, original in lines.items():
        line = norm(original)
        explicit = bool(re.search(r"(?<![a-z0-9_])" + re.escape(norm(col)) + r"(?![a-z0-9_])", line, re.I))
        if not unique and not explicit:
            continue
        for sentence in re.split(r"[。；;!\n]|(?<!\d)\.(?!\d)", line):
            def add(name, value):
                facts[name].add(value)
                refs.add(index)
            # Adjacent clauses may separate a direct setpoint from its explicitly
            # symmetric tolerance. Keep the verbatim evidence and both unit checks.
            if kind == "direct" and re.search(GOAL, sentence, re.I) and not LIMIT.search(sentence):
                sentence = re.sub(r",\s*(?:双侧|对称|允许)?(?:容差|公差|偏差)\s*(?:为|=|:)?\s*(?=±|\+/-)",
                                  " ", sentence)
            for clause in re.split(r"[,，](?!\d)", sentence):
                other = {p for p in SUBJECTS if re.search(p,clause,re.I)}
                if subjects and other and subjects != other:
                    notes.add("OTHER_MEASURE_EXCLUDED")
                    continue
                # Bind to the right-hand side, never to a unit found elsewhere on a line.
                origin = re.search(r"(?:[a-zA-Z](?:_?0|₀)|(?:起点|原点|基点|零点)(?:读数|坐标|位置)?|第\s*0\s*(?:点|次|步))"
                                   r"\s*(定义为|规定为|设为|取为|为|=|:=|is)\s*((?=[+\-.0-9]).*)$", clause)
                if declared and not origin and kind != "direct" and re.search(
                        r"(?:按|以)\s*0(?:\.0+)?\s*" + token + r"\s*为(?:起始坐标|起点|原点)",clause):
                    add("origin_i",Decimal(0))
                    add("origin",Decimal(0))
                    add("origin_error",Decimal(0))
                    continue
                if origin and kind != "direct":
                    rhs = origin[2].strip()
                    spread = pair.fullmatch(rhs)
                    bound = spread or scalar.fullmatch(rhs)
                    # A bare mathematical zero requires an explicit column or a
                    # same-symbol definition tied to a reading of this dimension.
                    symbol = origin[0][0]
                    same_reading = (unique and symbol.isascii() and symbol.isalpha() and
                                    re.search(r"(?<![A-Za-z])"+symbol+r"\s*(?:读数|reading)",sentence) and
                                    scalar.search(sentence))
                    zero = re.fullmatch(r"[+\-]?0+(?:\.0+)?",rhs) and (same_reading or explicit)
                    if not (bound or zero) or re.search(r"实测|测得|初测|未定义|不明|未知|未给|不提供",clause):
                        notes.add("UNBOUND_ORIGIN")
                        refs.add(index)
                        continue
                    add("origin_i", Decimal(0))
                    add("origin", num(bound[1]) if bound else Decimal(0))
                    if spread and not UNCERTAIN.search(sentence):
                        add("origin_error",num(spread[2]))
                    elif not spread and origin[1] not in ("为","is"):
                        add("origin_error",Decimal(0))
                    if kind == "unknown":
                        add("kind","position")
                    continue
                error = re.search(ERROR, clause, re.I)
                if error:
                    if (UNCERTAIN.search(sentence) or not BOUND.search(clause) or
                            re.search(r"未知|未给|缺失|无法|没有|未提供|not (?:given|known)",clause)):
                        notes.add("NO_ABSOLUTE_ERROR_BOUND")
                        refs.add(index)
                        continue
                    tail = clause[error.end():]
                    for m in scalar.finditer(tail):
                        if m.start() <= 32:
                            add("error", num(m[1]))
                    continue
                if kind == "direct" and LIMIT.search(clause) and (
                        subjects & other or explicit or not other) and not scalar.search(clause):
                    notes.add("UNBOUND_LIMIT")
                    refs.add(index)
                if not re.search(token, clause):
                    continue
                cue = text_kind(clause)
                if cue != "unknown" and (explicit or re.search(r"读数|各次|各点|表中|记录|列为|测得|记录值|reading", clause, re.I)):
                    if kind == "unknown" or explicit and not pair.search(clause):
                        add("kind", cue)
                if ("±" in clause or "+/-" in clause) and not pair.search(clause):
                    notes.add("UNBOUND_RANGE")
                    refs.add(index)
                    continue
                for m in pair.finditer(clause):
                    # Only a factor attached to this coefficient denotes sample
                    # order. In particular the N· in N·m belongs to the unit.
                    total = bool(re.search(r"(?<![A-Za-z0-9_])[inINkK]\s*[×*·xX]\s*$", clause[:m.start(1)])
                                 or re.match(r"\s*[×*·xX]\s*[inINkK]\b", clause[m.end(1):m.start(2)]))
                    if not (total or cue == "increment" or (explicit and kind != "position") or
                            (kind == "direct" and (cue == "direct" or re.search(GOAL, clause, re.I)))):
                        continue
                    prefix = "total_" if total else ""
                    add(prefix + "target", num(m[1]))
                    add(prefix + "tolerance", num(m[2]))
                if kind == "direct" and not pair.search(clause) and LIMIT.search(clause):
                    matched = False
                    for m in scalar.finditer(clause):
                        left = clause[:m.start()]
                        if re.search(r"(?:上限|不(?:得|应|能|可)?(?:超过|大于|高于)|至多|≤|<=|upper bound|at most)\s*(?:为|是|:|=)?\s*$", left, re.I):
                            add("upper", num(m[1]))
                            matched = True
                        if re.search(r"(?:下限|不(?:得|应|能|可)?(?:小于|低于)|至少|≥|>=|lower bound|at least)\s*(?:为|是|:|=)?\s*$", left, re.I):
                            add("lower", num(m[1]))
                            matched = True
                    if not matched:
                        notes.add("UNBOUND_LIMIT")
                        refs.add(index)
                    continue
                if not pair.search(clause) and re.search(GOAL, clause, re.I):
                    for m in scalar.finditer(clause):
                        if not re.search(r"上限|下限|超过|低于|至多|至少|≤|≥|[<>]", clause) and (
                                cue == "increment" or kind in ("increment", "direct") or explicit and kind == "unknown"):
                            add("target", num(m[1]))
    values = {"kind": kind, "unit": u}
    if kind != "unknown" and facts.get("kind"):
        facts["kind"].add(kind)
    for key, candidates in facts.items():
        if len(candidates) != 1 or key in ("error", "origin_error", "tolerance", "total_tolerance") and min(candidates) < 0:
            notes.add("CONFLICT_" + key.upper())
            if key == "kind":
                values["kind"] = "unknown"
            continue
        values[key] = next(iter(candidates))
    if "UNBOUND_ORIGIN" in notes or "CONFLICT_ORIGIN_ERROR" in notes:
        values.pop("origin",None)
    if (notes & {"CONFLICT_LOWER","CONFLICT_UPPER","UNBOUND_LIMIT","UNBOUND_RANGE"} or
            "lower" in values and "upper" in values and values["lower"] > values["upper"]) or (
            "tolerance" in values and ("lower" in values or "upper" in values)):
        notes.add("CONFLICT_LIMITS")
        for key in ("lower", "upper", "tolerance"):
            values.pop(key, None)
    if "origin" not in values:
        values.pop("origin_i", None)
        values.pop("origin_error", None)
    elif "origin_error" not in values:
        notes.add("UNKNOWN_ORIGIN_ERROR")
    return values, sorted(refs, key=int), notes


def mapped(row, lines):
    """An author must locate every constant in the contemporaneous original text.

    Presence is not validation of the interpretation. This is explicitly distinct
    from the automatic projection of the same sources.
    """
    references = row["refs"].split(",")
    if not all(k in lines for k in references) or len(references) != len(set(references)):
        raise ValueError("UNBOUND_REFERENCE")
    text = norm(" ".join(lines[k] for k in references))
    if row["kind"] not in {"position", "increment", "direct", "unknown"}:
        raise ValueError("UNKNOWN_KIND")
    u = unit(row["unit"])
    if u not in UNITS or (initial_unit(row["column"]) or u) != u:
        raise ValueError("UNIT_MISMATCH")
    if not initial_unit(row["column"]) and not any(
            re.search(re.escape(norm(row["column"]))+r"\s*[(\[]\s*"+re.escape(w)+r"\s*[)\]]",text)
            for w in UNITS if unit(w)==u):
        raise ValueError("UNBOUND_COLUMN_UNIT")
    if not any(re.search(r"(?<![A-Za-z])" + re.escape(w) + UNIT_END, text)
               for w in UNITS if unit(w) == u):
        raise ValueError("UNIT_NOT_CITED")
    # An author can identify an otherwise opaque column but cannot bless an
    # unrelated number or suppress conflicting evidence on other lines.
    values = {"kind": row["kind"], "unit": u}
    cited, _, _ = infer(row["column"], [row["column"]], {k:lines[k] for k in references}, declared=values)
    available, _, concerns = infer(row["column"], [row["column"]], lines, declared=values)
    if available["kind"] != values["kind"] or "CONFLICT_LIMITS" in concerns:
        raise ValueError("CONFLICTING_MAPPING")
    for field in MAPPING[6:-1]:
        if row[field] != "-":
            n = num(row[field])
            if n != cited.get(field) or n != available.get(field):
                raise ValueError("UNBOUND_OR_NEGATIVE_" + field.upper())
            values[field] = n
    if ("origin" in values) != ("origin_i" in values) or (
            "origin_i" in values and values["origin_i"] != int(values["origin_i"])):
        raise ValueError("INCOMPLETE_ORIGIN")
    return values, references, {"AUTHOR_REVIEW_REQUIRED"}


def bounds(x, err, goal, tol, lower, upper):
    if lower is not None or upper is not None:
        if err is None:
            return None, None, None, "UNKNOWN_ERROR"
        margins = ([x - lower] if lower is not None else []) + ([upper - x] if upper is not None else [])
        margin = min(margins)
        return None, None, None, ("OUTSIDE" if margin < -err else "INSIDE" if margin > err else
                                  "BOUNDARY" if margin == err else "OVERLAP")
    if goal is None:
        return None, None, None, "NO_TARGET"
    dx = x - goal
    if err is None:
        return dx, None, None, "UNKNOWN_ERROR"
    low, high = max(Decimal(0), abs(dx) - err), abs(dx) + err
    state = ("NO_LIMIT" if tol is None else "OUTSIDE" if low > tol else
             "INSIDE" if high < tol else "BOUNDARY" if high == tol else "OVERLAP")
    return dx, low, high, state


def add_error(a, b):
    return a + b if a is not None and b is not None else None


def measure(source, group, col, axis, rows, plan, notes):
    """Do not sum differences as independent errors on a cumulative reading."""
    points, summary = [], []
    kind, u = plan["kind"], plan["unit"]
    err, goal, tol = (plan.get(s) for s in ("error", "target", "tolerance"))
    origin, base, base_err = (plan.get(s) for s in ("origin_i", "origin", "origin_error"))
    total, total_tol = plan.get("total_target"), plan.get("total_tolerance")
    if kind == "unknown":
        notes.add("RAW_ONLY_NEED_MEANING")
    if kind in ("position", "increment") and origin is None:
        notes.add("NO_ORIGIN_LOCAL_ONLY")
    if err is None:
        notes.add("NO_ERROR_BOUND")
    if goal is None and total is None and "upper" not in plan and "lower" not in plan:
        notes.add("NO_TARGET")
    if kind == "direct" and total is not None:
        notes.add("IGNORED_CUMULATIVE_FOR_DIRECT")
    ids = [norm(row[axis]) for _, row in rows]
    seq = [int(s) if re.fullmatch(r"[+\-]?[0-9]{1,12}", s) else None for s in ids]
    count = Counter(seq)
    if kind == "position" and origin is not None and origin in count:
        recorded = [row[col] for (_, row), i in zip(rows, seq) if i == origin]
        try:
            match = len(recorded) == 1 and abs(num(recorded[0]) - base) <= (add_error(err, base_err) or 0)
        except ValueError:
            match = False
        if not match:
            notes.add("ORIGIN_CONFLICT")
            origin = None
    prev, old, origin_reached = None, None, False
    partial, uncertainty, length = Decimal(0), Decimal(0), 0
    block = 0
    groups = defaultdict(list)
    for (line, row), i in zip(rows, seq):
        try:
            if i is None or count[i] != 1:
                raise ValueError("MISSING_OR_REPEATED_INDEX")
            value = num(row[col])
        except ValueError as exc:
            notes.add(str(exc) + "_ROW_" + str(line))
            prev = None
            continue
        if prev is None or i != prev + 1:
            block += 1
            if block > 1:
                notes.add("ORDER_BREAK_ROW_" + str(line))
            origin_reached = block == 1 and i == (origin + 1 if origin is not None else None) and line == rows[0][0]
            partial, uncertainty, length = Decimal(0), Decimal(0), 0
            prev, old = (origin, base) if origin_reached else (None, None)

        def push(operator, x, e, target=None, limit=None, lower=None, upper=None):
            delta, lo, hi, status = bounds(x, e, target, limit, lower, upper)
            points.append((source, group, col, line, i, operator, u, x, e, target, limit, delta, lo, hi, lower, upper, status))
            groups[(block, operator)].append((i, x, delta, status))

        if kind == "position":
            push("raw", value, err)
            if prev is not None:
                before = base_err if origin_reached and length == 0 else err
                push("difference", value - old, add_error(before, err), goal, tol)
            if origin is not None:
                # A gap blocks its crossing difference, not a separately referenced position.
                target = (i-origin) * total if total is not None else None
                push("from_origin", value - base, add_error(base_err, err), target, total_tol)
        elif kind == "increment":
            push("interval", value, err, goal, tol)
            partial += value
            uncertainty = add_error(uncertainty, err)
            if origin_reached:
                target = (i-origin) * total if total is not None else None
                push("accumulated", partial, uncertainty, target, total_tol)
            else:
                push("segment_sum", partial, uncertainty, (length+1)*goal if goal is not None else None)
        elif kind == "direct":
            push("direct", value, err, goal, tol, plan.get("lower"), plan.get("upper"))
        else:
            push("raw", value, None)
        prev, old = i, value
        length += 1

    for (segment, operator), entries in groups.items():
        for scope, selected in [("full", entries), ("last_fifth", entries[-(len(entries)//5):])]:
            if scope != "full" and len(entries) < 5:
                continue
            vals = [x[1] for x in selected]
            fail = [x[0] for x in selected if x[3] == "OUTSIDE"]
            overlap = sum(x[3] in ("OVERLAP", "BOUNDARY") for x in selected)
            untested = sum(x[3] in ("NO_TARGET", "NO_LIMIT", "UNKNOWN_ERROR") for x in selected)
            contrast = "-"
            if operator in ("difference", "interval") and all(r[3] == "INSIDE" for r in selected):
                comparison = "from_origin" if operator == "difference" else "accumulated"
                ends = groups.get((segment, comparison), ())
                if ends and ends[-1][0] == selected[-1][0] and ends[-1][3] == "OUTSIDE":
                    contrast = "LOCAL_INSIDE_ENDPOINT_OUTSIDE"
            summary.append((source, group, col, operator, u, f"{segment}/{scope}", selected[0][0],
                            selected[-1][0], len(vals), sum(vals)/len(vals), min(vals), max(vals),
                            vals[-1], selected[-1][2], len(fail), overlap, untested, fail[0] if fail else None, contrast))
    return points, summary


def tables(source, data, lines, mapping, auto):
    """Do not bridge groups or assume that an unlabelled quantity is a coordinate."""
    refs, points, summary = [], [], []
    pin = sha256(data).hexdigest()

    def missing(reason, col="-", series="-"):
        refs.append([source, pin, series, col, *(["-"] * (len(DEFINITIONS)-5)), reason])

    try:
        names, rows = read_table(data)
    except (ValueError, csv.Error) as exc:
        missing(str(exc))
        return refs, points, summary
    axes = [s for s in names if label(s) in AXIS]
    groups = [s for s in names if label(s) in GROUP]
    columns = [s for s in names if s not in axes + groups]
    if auto and len(axes) != 1:
        missing("NEED_UNIQUE_AXIS")
        return refs, points, summary
    if auto and not columns:
        missing("NO_MEASUREMENTS")
    candidates = [(axes[0], groups, col, {}) for col in columns] if auto else [
        (r["axis"], r["groups"].split(",") if r["groups"] != "-" else [], r["column"], r)
        for r in mapping]
    for axis, keys, col, custom in candidates:
        labels = [axis, *keys, col]
        if not set(labels) <= set(names) or len(set(labels)) != len(labels) or not set(groups) <= set(keys):
            missing("MISSING_OR_CONFLICTING_COLUMNS", col)
            continue
        partitions = defaultdict(list)
        for line, row in enumerate(rows, 2):
            combo = tuple(row[k] for k in keys)
            if any(norm(x).casefold() in UNKNOWN or "|" in x or "=" in x or len(x)>96 for x in combo):
                missing("MISSING_OR_AMBIGUOUS_GROUP_ROW_" + str(line), col)
                continue
            partitions[combo].append((line, row))
        if len(partitions) > 128:
            missing("TOO_MANY_GROUPS", col)
            continue
        tags = {norm(v).casefold() for combo in partitions for k,v in zip(keys,combo)
                if label(k) not in REV and re.fullmatch(r"[a-zA-Z]+[0-9]+", norm(v))}
        for key, part in partitions.items():
            scope = dict(zip(keys, key))
            group = " | ".join(k+"="+v for k,v in scope.items()) or "-"
            try:
                local, excluded = scoped_lines(lines, scope, tags)
                plan, used, notes = infer(col, columns, local) if auto else mapped(custom, local)
                notes.update(excluded)
                if not any(label(x) in REV for x in keys):
                    notes.add("REVISION_UNVERIFIED_LOCAL_ONLY")
                if not any(label(x) not in REV for x in keys):
                    notes.add("OBJECT_UNVERIFIED_LOCAL_ONLY")
                p, s = measure(source, group, col, axis, part, plan, notes)
                points.extend(p)
                summary.extend(s)
                refs.append([source, pin, group, col, axis, *[plan.get(k) for k in MAPPING[4:-1]],
                             plan.get("lower"), plan.get("upper"), ",".join(used) or "-",
                             " | ".join(lines[n] for n in used) or "-",
                             ",".join(sorted(notes)) or "-"])
            except (ValueError, ArithmeticError) as exc:
                missing(str(exc), col, group)
    return refs, points, summary


def review(case, stage, supplied):
    """Consume only pinned original inputs. Later material never amends the first projection."""
    if stage == "update":
        return {}
    late = stage == "impact"
    prefix = "quantity-later-" if late else "quantity-"
    mapping = case / ("quantities-later.tsv" if late else "quantities.tsv")
    if late:
        raw = case / "observations.tsv"
        supplied = [(raw, raw.read_bytes())] if raw.is_file() else []
        notes = case / "measurement-notes.md"
        text = notes.read_text(encoding="utf-8") if notes.is_file() else ""
    else:
        text = (case / "main.md").read_text(encoding="utf-8")
    lines = evidence(text)
    inputs = [(p.name, b) for p, b in supplied if p.suffix.lower() == ".tsv"]
    seen = Counter(label(k) for k, _ in inputs)
    specs = {"auto": []}
    if mapping.is_file():
        try:
            names, records = read_table(mapping.read_bytes())
            if names != MAPPING or len({(r["source"], r["column"]) for r in records}) != len(records):
                raise ValueError("MAPPING_HEADER_OR_DUPLICATE")
            if not {r["source"] for r in records} <= {s for s, _ in inputs}:
                raise ValueError("UNKNOWN_TABLE")
            specs["author"] = records
        except (ValueError, csv.Error) as exc:
            specs["author"] = str(exc)
    outputs = {}
    for mode, specs_for_mode in specs.items():
        reports = [[], [], []]
        if isinstance(specs_for_mode, str):
            reports[0].append(["-"] * (len(DEFINITIONS)-1) + ["MAPPING_BLOCKED_" + specs_for_mode])
        else:
            for source, data in inputs:
                explicit = [r for r in specs_for_mode if r["source"] == source]
                header = data[:4096].split(b"\n", 1)[0].decode("utf-8-sig", "replace").split("\t")
                if mode == "author" and not explicit or mode == "auto" and not any(
                        label(k.strip('"')) in AXIS or initial_unit(k) for k in header):
                    continue
                if seen[label(source)] != 1:
                    reports[0].append([source, sha256(data).hexdigest(), *(["-"]*(len(DEFINITIONS)-3)), "DUPLICATE_TABLE"])
                    continue
                with localcontext() as context:
                    context.prec = 96
                    for dst, src in zip(reports, tables(source, data, lines, explicit, mode == "auto")):
                        dst.extend(src)
        if reports[0]:
            for name, cols, report in zip(("basis", "points", "summary"), (DEFINITIONS, POINTS, SUMMARY), reports):
                outputs[prefix + mode + "-" + name + ".tsv"] = printed(cols, report, mode.upper())
    return outputs
