"""WF-001 delivery requirements. No artifact verification or release authority."""
import re
from pathlib import Path
from types import SimpleNamespace

from delivery_scope import keyed, read
from research_trace import require

NAME = "delivery-goals.tsv"
SUPPLEMENT = "delivery-sources.tsv"
TEMPLATE = "framework/templates/" + NAME
ASSETS = ("framework/tools/delivery_goals.py", "framework/tools/delivery_scope.py", TEMPLATE)
KINDS = {
    "图纸": "engineering drawing", "模型": "CAD model", "报告": "technical report",
    "清单": "bill of materials", "记录": "inspection record", "实物": "sample inspection",
    "其他": "technical documentation", "导航": "document index",
}
SOURCES = {"用户", "合同", "受控", "公开重建", "待补"}
HTML = re.compile(r"x?html?|网页", re.I)
INDEX = re.compile(r"链接|导航|目录页|索引页|看板|工作台|https?://", re.I)
EMPTY = {"", "-", "?", "？", "待定", "占位", "待补", "不详", "未知", "tbd", "n/a", "todo"}

BRIEF = """
按 engineering-delivery 技能和 framework/docs/delivery-scope.md 填 case/delivery-goals.tsv，再拆任务。
先区分设计输入、交付范围与收件模板。按 delivery-intake.tsv 逐件处理。未知用途或权限只确认差异。
从结果拆到每个图表、字段和签字，绑定出处、原始证据、前置工作与复验。用 delivery-plan 核对并排序，回填现有任务。
接续先对回原要求和分件清单。换报告不删独立交件。按用途核取舍、曲线与原始数据、失败及复验。
机械项目分别核工艺图、工序卡、BOM、CAD、CAM、CAE。实交与异目录解压后运行 delivery-bundle，调用 check-bundle.py。
从用途和收件人倒推每个可独立验收的交付件、版本、格式、内容、证据和验收条件。
先查用户原话、委托交接、用户及合同锁定的样本。已给或已委托就复用，不重复问。冲突留缺口。
ASK_USER_FOR_TEMPLATE 时只补问尚缺的交付样本、收件人规范、关键验收用途。待答填待补并写恢复条件。
沉默不授权。仅暂停相应模板查找，其余工程调研照常。只有用户确认没有或明确委托代查，
才在首稿封存后按 TEMPLATE_SEARCH 的回执主动搜索并打开完整公开样本，
核版本、页次及适用性，去身份化重建所需字段和版式。公开检索只用通用词。登记不代表取证。
保留原件定位和缺项，按原决策号写回 later.md，处置时按需补 case/delivery-sources.tsv。
完整 HTML 报告或说明书须离线实开并逐项核正文。目录、看板、链接不能代交报告。
遇到装配或多特征约束，先冻结联合判据，读回图面和工艺极限。线性组合运行 fit-check。
单项合格不得代替组合或工况合格。越界先整改并复算，未过只存退回记录，从当前送审清单移除。
图纸、模型、清单、记录和实物须分项交付，不能用 HTML 代替。目标表不证明实交、签审或合格。
"""


# Only the original request can delegate template research. Phrases in the
# goals table, attachments, tool flags or a researcher's notes cannot do so.
AUTHORITY = "delivery-direction.tsv"
SUBJECT = r"(?:客户|用户|收件人)?(?:交付|提交|验收)?(?:样本|样张|模板|范本|样板|收件人规范)"
SUBJECTS = SUBJECT + r"(?:(?:或|和|、|与|/)" + SUBJECT + r")*"
SEARCH = r"(?:请)?(?:由)?(?:你|你们|系统|Agent)?(?:自行|自主|自己)(?:去)?(?:网上|上网)?(?:查找|寻找|搜索|检索|找|重建|制定|确定)(?:一下|下)?"
DIRECTIVES = (
    ("NO_TEMPLATE", r"(?:(?:我)?只(?:给了|有|提供了?)(?:一张)?外形图[，,])?(?:我这|这份|这套)?交付清单没有模板(?:[，,](?:请|你|请你)?(?:去|自行|自己)?(?:上网|网上)?(?:查|找|调研|搜索)(?:网上的)?(?:标准|公开)?模板)?"),
    ("WAIT", r"(?:请)?(?:不要|不得|禁止|勿|先别|等我|稍后|暂时不).{0,20}" + SUBJECTS),
    ("SUPPLIED", r"(?:(?:请)?(?:按|使用|沿用)(?:附件|我给的|我提供的)(?:中|的)?"+SUBJECTS+
        r"|"+SUBJECTS+r"(?:已给出|已提供|见附件|在附件中?|随附)|(?:我)?已(?:经)?提供(?:了)?"+SUBJECTS+r")"),
    ("NO_TEMPLATE", r"(?:(?:我|客户|我们|我这边)?(?:确认)?(?:没有|暂无|无)(?:现成的?|可用的?)?"+SUBJECTS+
        r"|"+SUBJECTS+r"\s*[：:]?\s*(?:没有|无|暂无))(?:[，,]"+SEARCH+r"(?:"+SUBJECTS+r")?)?"),
    ("DELEGATED", r"(?:"+SEARCH+r"(?:完整的?)?(?:公开)?"+SUBJECTS+
        r"|(?:我)?全权委托(?:你)?(?:处理|查找|寻找|检索)"+SUBJECTS+
        r"|"+SUBJECTS+r"\s*[：:]?\s*(?:"+SEARCH+r"|(?:由你)?全权委托(?:你)?(?:处理|查找|寻找)?|由你全权处理))"),
)
PERMITTED = {"NO_TEMPLATE", "DELEGATED"}


def direction(wf, request, previous, inputs):
    """Preserve the original directive's locator across a verified same-decision handoff."""
    for i, line in reversed(list(enumerate(request.splitlines(), 1))):
        for clause in reversed(re.split(r"[。；;!！]", line)):
            for action, pattern in DIRECTIVES:
                if re.fullmatch(pattern, clause.strip(), re.I):
                    return f"{action}\t{wf.digest(request.encode())}\t{i}\n"
    if any(re.search(SUBJECT, p.stem) for p in inputs):
        return "CHECK_SUPPLIED\t-\t-\n"
    # intake() authenticates the registered predecessor before reading this instruction.
    if previous is not None and (previous/AUTHORITY).is_file():
        return (previous/AUTHORITY).read_text(encoding="utf-8")
    return "UNCONFIRMED\t-\t-\n"


def intake(wf, folder, request, previous, inputs, rows):
    baseline = None
    if previous is not None:
        prior = previous/"case"/NAME
        retained = previous/"delivery-baseline.tsv"
        locked = (previous/"delivery-input.sha256").exists()
        require(not prior.is_symlink() and not retained.is_symlink(), 'DELIVERY_BASELINE_REQUIRED')
        # Header-only planning templates are not editions. Carry the last real table through an empty round.
        if not locked and (not prior.exists() or prior.read_bytes() == (wf.ROOT/TEMPLATE).read_bytes()):
            prior = retained
        if locked or prior.exists():
            baseline = load(prior, wf.ROOT)
            if retained.exists() and prior != retained:
                require(load(retained, wf.ROOT).keys() <= baseline.keys(), 'DELIVERY_SCOPE_CHANGED')
            wf.put(folder/"delivery-baseline.tsv", prior.read_bytes())
            if rows is not None:
                inspect(rows, baseline)
                missing = sorted(baseline.keys() - rows.keys())
                if missing:
                    raise ValueError("DELIVERY_SCOPE_CHANGED " + ",".join(missing)[:120])
    record = direction(wf, request, previous, inputs)
    if rows and all(r["模板来源"] in {"用户","合同"} for r in rows.values()) and record.startswith("UNCONFIRMED"):
        record = "CHECK_SUPPLIED\t-\t-\n"
    wf.put(folder/AUTHORITY, record)
    action = record.split("\t", 1)[0]
    # Source role is per deliverable. A supplied product drawing does not fill the form gaps.
    plan = ["文档ID\t原来源\t处理\t边界\n"]
    for key, row in (rows or {"范围待拆":{"模板来源":"待补"}}).items():
        origin = row["模板来源"]
        if origin in {"用户","合同"}:
            step="逐页拆接收方要求"
        elif origin in {"公开重建","受控"}:
            step="先核既有依据及适用范围"
        elif action in PERMITTED:
            step="只查缺项并保存查证记录"
        elif action in {"CHECK_SUPPLIED","SUPPLIED"}:
            step="拆已给样本并确认剩余范围"
        else:
            step="只确认缺少的模板或委托"
        plan.append(f"{key}\t{origin}\t{step}\t设计输入不代交付模板，样本数值不传用\n")
    wf.put(folder/"delivery-intake.tsv", "".join(plan))
    if rows and action!="WAIT" and all(row["模板来源"] != "待补" for row in rows.values()):
        print("TEMPLATE_REUSE CHECK_EXISTING NO_NEW_LOOKUP")
    elif action in PERMITTED:
        print("TEMPLATE_SEARCH", action, "ONLY_IF_MISSING AFTER_FIRST")
    elif action in {"SUPPLIED", "CHECK_SUPPLIED"}:
        print("TEMPLATE_REUSE CHECK_SUPPLIED NO_NEW_LOOKUP")
    elif action == "WAIT":
        print("TEMPLATE_SEARCH WAIT_USER NO_NEW_LOOKUP")
    else:
        print("ASK_USER_FOR_TEMPLATE", "仅补问未确认项。优先索取接收方的交付样本或收件人规范，沿用已明确的收件人和验收用途，缺哪项才问哪项。用户明确没有模板或委托后再代查。")


class Goals(dict):
    """Loaded goals keep their source path so continuation checks cannot be skipped."""
    def __init__(self, *args, source=None, root=None):
        super().__init__(*args)
        self.source = Path(source) if source is not None else None
        self.root = Path(root) if root is not None else None
        self.baseline_checked = False


def load(path, root):
    """Validate the planning contract, including when it is supplied outside a run."""
    require(path.is_file() and not path.is_symlink(), "MISSING_DELIVERY_GOALS")
    items = read(path)
    header = (root / TEMPLATE).read_text(encoding="utf-8").rstrip("\n").split("\t")
    require(list(items[0]) == header, "DELIVERY_GOALS_HEADER")
    rows = keyed(items, "文档ID")
    for key, row in rows.items():
        kind, origin = row["交付类别"], row["模板来源"]
        require(kind in KINDS and origin in SOURCES, "DELIVERY_CLASS_OR_SOURCE " + key)
        for col, value in row.items():
            if col != "模板来源":
                require(value == value.strip() and value.casefold() not in EMPTY
                        and (value != "无" or col == "缺口与恢复条件")
                        and not any(c in value for c in "\n\t\r\x00"),
                        f"DELIVERY_FIELD {key} {col}")
        if kind != "导航":
            require(not re.fullmatch(r"(?:仅|只有)?(?:目录|看板|链接|索引|超链接|导航|工作台)(?:页|列表)?",
                                     row["必交内容或实物"]), "NAVIGATION_NOT_DELIVERY " + key)
        if origin == "待补":
            require(row["缺口与恢复条件"] != "无", "MISSING_RECOVERY " + key)
        if origin == "公开重建":
            require(re.search(r"https?://[^\s/]+/\S+", row["来源定位"]),
                    "MISSING_PUBLIC_ORIGINAL " + key)
        for col in ("正式格式", "中性格式"):
            value = row[col]
            if value.startswith("不适用"):
                require(re.fullmatch(r"不适用[（(].+[）)]", value), "FORMAT_REASON " + key)
            if kind != "导航":
                require(not INDEX.search(value), "NAVIGATION_NOT_DELIVERY " + key)
                if HTML.search(value):
                    require(kind == "报告", "HTML_NOT_DELIVERY " + key)
        if kind not in ("实物", "导航"):
            require(not row["正式格式"].startswith("不适用"), "MISSING_FORMAL_FORMAT " + key)
    require(any(r["交付类别"] != "导航" for r in items), "NAVIGATION_ONLY")
    return Goals(rows, source=path, root=root)


def continuation_baseline(rows):
    """Return the prior goals file when this table is a continuation edition."""
    source = getattr(rows, "source", None)
    if source is None:
        return None
    source = Path(source).absolute()
    if source.name == "受控目标.tsv" and source.parents[1].name == "inputs":
        match = re.fullmatch(r"rd-(r\d\d[a-z])-(\d{8})", source.parent.name, re.I)
        if not match:
            return None
        current = (match.group(1).upper(), match.group(2))
        candidates = []
        for path in sorted(source.parents[1].glob("rd-r*-*/受控目标.tsv")):
            if path == source or path.is_symlink():
                continue
            other = re.fullmatch(r"rd-(r\d\d[a-z])-(\d{8})", path.parent.name, re.I)
            if not other:
                continue
            key = (other.group(1).upper(), other.group(2))
            if key[0][:3] == current[0][:3] and key < current:
                candidates.append((key, path))
        return max(candidates)[1] if candidates else None
    if source.name == NAME:
        marker = source.parent.parent/"delivery-baseline.tsv"
        if marker.is_file() and not marker.is_symlink():
            return marker
    return None


def compare(before, after):
    """Only the explicitly missing source can be supplied in-place at update."""
    require(before.keys() == after.keys(), "DELIVERY_SCOPE_CHANGED")
    for key, old in before.items():
        allowed = {"模板来源", "来源定位", "缺口与恢复条件"} if old["模板来源"] == "待补" else set()
        changed = {c for c in old if old[c] != after[key][c]}
        require(changed <= allowed, "DELIVERY_REOPEN " + key + " " + old["变更重开"])


def inspect(rows, baseline=None):
    prior = continuation_baseline(rows)
    if baseline is not None and prior is not None:
        actual = getattr(baseline, 'source', None)
        require(actual and actual.resolve() == prior.resolve() and baseline == load(prior, rows.root),
                'DELIVERY_BASELINE_MISMATCH')
    if baseline is None and not getattr(rows, "baseline_checked", False):
        if prior is not None:
            print("DELIVERY_BASELINE_REQUIRED", prior)
            raise ValueError("DELIVERY_BASELINE_REQUIRED")
    if baseline is not None:
        scope = sorted(rows.keys() ^ baseline.keys())
        if scope:
            print("DELIVERY_SCOPE_CHANGED", ",".join(scope))
        for key in sorted(rows.keys() | baseline.keys()):
            if baseline.get(key) != rows.get(key):
                print("DELIVERY_REOPEN", key, (rows.get(key) or baseline[key])["变更重开"])
    gaps = [key for key, row in rows.items() if row["缺口与恢复条件"] != "无"]
    for key, row in rows.items():
        if row["交付类别"] == "报告" and HTML.search(row["正式格式"] + " " + row["中性格式"]):
            print("HTML_BODY_REVIEW_REQUIRED", key, "CHECK_OFFLINE_CONTENT NO_TRANSFER")
    print("DELIVERY_GOALS PLAN_ONLY", len(rows), "GAPS", ",".join(gaps) or "-", "HOLD NO_TRANSFER")
    return gaps


def stage(folder, root, stage):
    case = folder / "case"
    goals = load(case/NAME, root)
    marker = folder / "delivery-baseline.tsv"
    if marker.is_file() and not marker.is_symlink():
        baseline = load(marker, root)
        inspect(goals, baseline)
        require(baseline.keys() <= goals.keys(), 'DELIVERY_SCOPE_CHANGED')
        goals.baseline_checked = True
    supplement = case/SUPPLEMENT
    if supplement.exists():
        require(stage == "update", "EARLY_DELIVERY_SOURCES")
        actual = load(supplement, root)
        compare(goals, actual)
        later = (case/"later.md").read_text(encoding="utf-8").splitlines()
        for key, row in actual.items():
            if row != goals[key]:
                require(any(key in line and row["来源定位"] in line for line in later),
                        "UNBOUND_DELIVERY_SOURCE " + key)
        goals = actual
        goals.baseline_checked = True
    if (folder/AUTHORITY).read_text().split("\t", 1)[0] not in PERMITTED:
        for key, row in goals.items():
            if row["模板来源"] == "公开重建":
                print("TEMPLATE_AUTHORITY_UNVERIFIED", key, "VERIFY_USER_HANDOFF HOLD NO_TRANSFER")
                row["缺口与恢复条件"] = "需核实用户提供的样本或委托，保留原始缺口"
    return goals


def lookup(wf, folder, rows):
    """Reserve a single public lookup for the host. Never send private input."""
    missing = {r["交付类别"] for r in rows.values() if r["模板来源"] == "待补"}
    if not missing:
        return
    action = (folder/AUTHORITY).read_text().split("\t", 1)[0]
    if action not in PERMITTED:
        print("TEMPLATE_SEARCH", "WAIT_USER" if action in {"WAIT", "UNCONFIRMED"} else "CHECK_SUPPLIED",
              "NO_NEW_LOOKUP HOLD NO_TRANSFER")
        return
    cfg = wf.consult.info(folder)
    if cfg["mode"] == "off" or wf.user_stops((folder/"request.md").read_text(), "public"):
        print("TEMPLATE_SEARCH USER_DISABLED LOCAL_ONLY HOLD NO_TRANSFER")
        return
    if cfg["state"] != "REQUESTED":
        print("TEMPLATE_SEARCH", cfg["state"], "CHECK_PRIOR HOLD NO_TRANSFER")
        return
    query = "complete public example " + " ".join(KINDS[k] for k in sorted(missing))
    try:
        status = wf.consult.operation(wf.ROOT, folder, SimpleNamespace(
            command="lookup", round=int(cfg["round"]), query=query))
    except (ValueError, OSError) as exc:
        print("TEMPLATE_SEARCH BLOCKED", type(exc).__name__, "HOLD NO_TRANSFER")
        return
    if status.startswith("LOOKUP_RESERVED"):
        print("TEMPLATE_SEARCH", status, "AGENT_SEARCH_REQUIRED", query, "NO_RESULT_YET NO_TRANSFER")
    else:
        print("TEMPLATE_SEARCH", status, "CHECK_PRIOR HOLD NO_TRANSFER")
