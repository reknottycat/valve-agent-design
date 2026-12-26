"""WF-001. Route ordinary engineering requests, then join recorded AR-002 work.

Codex writes the reasoning. This local entry prepares its instructions and
executes the real preflight, seals and dependency audits. Never a release gate.
"""
import argparse
import csv
import hashlib
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import research_consult as consult
from drawing_gate import CAD, LANGUAGE, manufacturing

SKILL = ".agents/skills/engineering-association-research"
SEAL = f"{SKILL}/scripts/seal_stage.py"
PREFLIGHT = "framework/tools/research_preflight.py"
STUDY = "framework/tools/association_study.py"
TRACE = "framework/tools/research_trace.py"
CORE = (PREFLIGHT, TRACE, "framework/tools/failure_review.py", "framework/tools/next_action.py", "framework/tools/engineering_workflow.py", "framework/tools/research_consult.py")
EXTRA = (f"{SKILL}/SKILL.md", f"{SKILL}/references/recording.md", SEAL, STUDY)
WORKER = tuple(f"framework/tools/{name}.py" for name in
               ("research_actions","consult_budget","research_sources","research_scope","research_providers","research_originals","scientific_research"))
STAGES = ("first", "impact", "update")
DRAFTS = (("first.tsv", "tasks.tsv"), ("later.md", "challenge.tsv"), ("update.tsv",))
DECIDER = ("framework/tools/decision_review.py", "framework/tools/premise_check.py")
QUANTITY = "framework/tools/quantity_review.py"
DIAGNOSTIC = "framework/tools/quantity_diagnostic.py"
LATER_QUANTITY = ("observations.tsv", "measurement-notes.md", "quantities-later.tsv")
CUES = {
    "异常或新证据": r"异常|反例|不合格|失效|漏[液水油气]|开裂|断裂|卡滞|卡住|超[限差温压]|磨损|振动|故障|返修|干涉|试验发现|实测|failure|fault|jammed|fractur|vibration|counterexample|overheat|leakage",
    "工况或要求": r"工况|载荷|温升|耐温|压力|低温|高温|转速|温差|寿命|承载|额定|流量|介质|扭矩|压差|operating\s+(?:condition|temperature)|new\s+requirement|duty cycle|load case|torque|fatigue",
    "结构或接口": r"结构|工艺|材料|几何|运动副|装配|机构|刚度|传动|公差|零[件部]|紧固|轴承|壳体|壁厚|孔径|密封|配合面|法兰|支[架座承]|叶轮|导轨|接触面|部件|间隙|毛坯|弹簧|模具|轴径|减重|mechanic|assembl|material|mounting|bracket|bearing|clearance|bushing|tolerance|housing|fixture|fastener|machining|seal\b",
    "工程量": r"(?:Ø|⌀|φ)\s*\d|\d(?:\.\d+)?\s*(?:毫米|厘米|千瓦|千克|度电|转/分|MPa|mm\b|kPa|rpm|kW|N[· ]?m|℃|°C)",
    "研发": r"研发|产品要求|技术要求|设计(?:一|新|变更|方案|评审|优化|任务)|试制|样机|选型|改型|可靠性|design (?:a |an |review|change)|redesign|prototype|product specifications",
}
EDITORIAL = r"翻译|译成|译为|翻[成为到](?="+LANGUAGE+r")|原表排序|按.{0,6}排序|排版|目录格式|错别字|标点|字体|行距|改名|重命名|错字|拼写|标题层级|链接失效|修正链接|typo|spelling|formatting|rename (?:the )?file"
CHANGE = r"取消|去掉|拆除|移除|删去|撤掉|替代|更改|修改|外移|内移|变更|变动|调整|挪动|[增削加]减|变为|改为|改变|增加|新增|换成|去除|评估|选型|异常|试制|能否|试验发现|设计|判定|优化|换为|替换为|改用|增厚|减薄|加厚|提高|降低|升至|改制|改孔|移位|重算|新增|更换|校核|核算|核查|复核|能否|改成\s*[ØΦ\d]|(?:减|增|降|调|改)至|redesign|replace|increase|reduce|recalculate"
DELIVERY_INTENT = (r"研发|研制|调研|研究(?:一|新|方案|设计|报告)|改型|设计(?!判据)|建模|出图|交付|送审|验收(?:报告|资料|记录|文件|方案|清单)|"
                   r"(?:出具|编制|提交|提供|生成).{0,15}(?:报告|图纸|样件|明细表|清单|技术文件)|"
                   r"\b(?:design|redesign|deliverables?|prototype|product research|acceptance (?:report|documentation|plan))\b")
ARTIFACTS = CAD


BASIS = "判据依据与适用性"
LIMIT = (r"判据|阈值|门槛|限值|容差|合格线|验收(?:标准|条件|要求|规范|准则)|收敛(?:线|标准|条件)|"
         r"停止条件|安全系数|允[许用](?:误差|偏差|应力)|上限|下限|(?:acceptance|stopping|convergence) criteri|"
         r"\b(?:thresholds?|tolerances?|allowable (?:error|stress)|safety factor)\b")
SELECT_LIMIT = (r"设(?:置|定|为)|定为|制定|拟定|新定|选取|取值|按\s*[\d.]+\s*取|沿用|照搬|继承|套用|仍用|继续用|采用|"
                r"调整|修改|改动|更改|改成|改为|提高|降低|放宽|收紧|放开|调到|调为|改到|启用|废除|取消|"
                r"比较|评估|复核|核对|校核|审查|确认|放行|判断|判定|筛选|筛掉|淘汰|拒收|合格|"
                r"能否|可否|是否|合理|依据|来自|适用|不达标|仍未|未通过|反例|要不要|根据|按.{0,8}(?:原|旧|现有)|"
                r"\b(?:use|adopt|keep|apply|reuse|relax|tighten|raise|reduce|accept|evaluate|review|set|change)\b")
NUMERIC_RULE = (r"(?:[<>≤≥]=?|不(?:小|大|低|高)于|不得超过|大于|小于|至少|最多|不超过)"
                r"\s*[+\-]?(?:\d|\.\d)")
RECHECK = (
    ("长期未达", r"不收敛|[没未](?:有|能)?收敛|收敛不了|不达收敛|(?:长期|反复|连续|多次|始终|一直|迭代|算了).{0,18}(?:未达|达不到|没达|没过|不过|不合格|未过|未通过|不通过|超限|超标)|"
                r"not converg|fail(?:s|ed|ing)? to converge|never converg|persistent (?:violations?|failure)"),
    ("争议", r"过严|太严|过松|太松|放宽|收紧|放开|过于严格|限值争议|门槛太高|too (?:strict|loose)|overly strict"),
    ("跨版本", r"跨版本|版本(?:升级|变更|更换|不同)|换(?:了|成).{0,8}版本|改版|(?:新|不同)版本|升级(?:后|至|到)|new (?:solver )?version|after (?:an? )?upgrade"),
    ("反例", r"反例|反证|误判|误放|误拒|误报|漏判|漏报|假收敛|伪收敛|(?:通过|合格|达标).{0,30}(?:失效|泄漏|故障|开裂|损坏|不合格)|counterexample|false (?:pass|convergence|positive|negative)"),
)


ASSUMPTIONS = ("framework/tools/assumption_audit.py", "framework/tools/review_cycle.py",
               "framework/tools/decision_review.py", "framework/review/assumption-lens.md")
AUDIT_DESIGN = r"模型(?:选择|选型|预测|检验|边界|简化|校准|结果)|选用模型|建模|仿真|模拟(?:结果|计算)|预测|估算|外推|推算|试算|沿用|跨版|反例|反证|采信|放行|复审|简化|(?i:\bsimulat\w*|\bestimat\w*|\bpredict\w*|\bmodel (?:selection|validation)|\breuse\b)"
AUDIT_DECISION = r"采用|选用|承接|决策|建议|能否|是否|可否|改用|推广|适用|换版|改版|改型|沿用|继续用|批准|转产|评估|判断|验收|复核|审查|审图|交付|放行|核算|比较|验证|判定|证明|校核|分析|复查|设计|重算|核实|核对|更换|允许|可用|accept|verify|assess|evaluate|review"


def consequence(text, reason):
    if re.search(AUDIT_DESIGN,text,re.I):
        return "研究结果、模型或跨版使用"
    if "整理记录同时要求判断" in reason:
        return "整理记录与工程判断"
    if "工程复审范围" in reason or "制造方案前置审查" in reason:
        return "产品与交付复查"
    if "异常或新证据" in reason or BASIS in reason:
        return "反例、实测或判据"
    if re.search(AUDIT_DECISION+"|"+CHANGE,text,re.I):
        return "工程决策"
    return ""


def prepare_audit(folder, state, scope):
    if not scope:
        return ""
    if not all((ROOT/name).is_file() for name in ASSUMPTIONS):
        # Existing core-only deployments (no ER or source-audit package at all)
        # can still replay their formal graph. A partial package fails closed.
        package=("framework/tools/assumption_audit.py","framework/review/assumption-lens.md",
                 "framework/tools/engineering_review.py","framework/tools/review_cycle.py")
        role = "MISSING_COMPONENT" if any((ROOT/p).is_file() for p in package) else "CORE_ONLY"
        put(folder/"assumption-scope.tsv","reason\trole\tinput\n"+scope+"\t"+role+"\t-\n")
        print("ASSUMPTION_AUDIT BLOCKED",role,"NO_TRANSFER")
        return "\n缺少原始资料核查组件。继续主线，相关用途待补查，不得传值。\n"
    import assumption_audit as aa
    case=folder/"case"
    raw=(case/"main.md").read_bytes()
    request=(folder/"request.md").read_text()
    allowed=state=="REQUESTED" and not user_stops(request,"model")
    role="HOST_OR_SELF" if allowed else "SELF_ONLY"
    inputs=folder/"assumption-input"
    inputs.mkdir()
    for name,body in aa.packet(raw).items():
        put(inputs/name,body)
    put(case/"assumptions.sha256",implementation(ASSUMPTIONS))
    put(folder/"assumption-scope.tsv","reason\trole\tinput\n"+scope+"\t"+role+"\t"+digest(raw)+"\n")
    print("ASSUMPTION_AUDIT",role,inputs,"BEFORE_JOIN NO_TRANSFER")
    return aa.BRIEF+("同一轮 Codex 内部审查优先代替泛化建议，不追加轮次。\n" if allowed else
                     "本轮只做主线自查，不另派咨询。已覆盖的同版证据先核再用。\n")


def check_assumptions(folder):
    case=folder/"case"
    if not (case/"assumptions.sha256").is_file():
        if any((case/n).exists() for n in ("conditions.tsv","assessment.tsv","usage.tsv")):
            raise ValueError("ASSUMPTION_WORKER_UNAVAILABLE")
        return False
    if (case/"assumptions.sha256").read_text()!=implementation(ASSUMPTIONS):
        raise ValueError("ASSUMPTION_WORKER_DRIFT")
    import assumption_audit as aa
    for name,body in aa.packet((case/"main.md").read_bytes()).items():
        path=folder/"assumption-input"/name
        if path.is_symlink() or path.parent.is_symlink() or path.read_bytes()!=body:
            raise ValueError("ASSUMPTION_INPUT_DRIFT")
    return True


def basis_cues(text):
    """Describe decisions needing a basis check. No limits, component names or case answers."""
    has_limit = re.search(LIMIT, text, re.I)
    has_numeric = re.search(NUMERIC_RULE, text)
    selected = re.search(SELECT_LIMIT, text, re.I)
    causes = [k for k, p in RECHECK if re.search(p, text, re.I)
              and (k != "跨版本" or has_limit or has_numeric or
                   re.search(r"收敛|判定|合格|放行|达标|验收|判别|沿用|适用|acceptance", text, re.I))]
    if (has_limit and (selected or has_numeric)) or (has_numeric and selected):
        causes.append("制定或沿用")
    if "id\tissue\tscope\trevision\tcondition\tmetric\tunit\top\tlimit\tproposer\tkind\teffect\t" in text:
        causes.append("规则表")
    return causes


def digest(data):
    return hashlib.sha256(data).hexdigest()


def put(path, value):
    with path.open("xb") as out:
        out.write(value.encode("utf-8") if isinstance(value, str) else value)


REVIEW_SCOPES = {
    "图样": r"审图|图样|加工图|图纸|生产图|出图|工程图|图模|零件图|装配图|明细栏|工作图|(?:这|那|本|此|该|一套)(?:张|个|套|批)?图.{0,12}(?:交付|生产|加工|试制|下发|车间|量产)|(?<![a-z0-9_])BOM(?![a-z0-9_])|production drawing|drawing review",
    "选材": r"选材|换料|选用材料|材料.{0,7}(?:替代|代用|替换|升级|等效)|代用材料|材质|牌号|(?:替代|改用|换成|更换为).{0,11}(?:钢|铝|铜|合金|铸铁|橡胶|树脂)|(?:更换|替换|升级|替代|改用|更改|变更|核对|核查|评审).{0,8}材料|合金.{0,8}(?:替代|互换)|material (?:substitution|selection)",
    "精度": r"公差|平面度|垂直度|位置度|同轴度|极限偏差|配合等级|配合表|形位|粗糙度|量规|量测方案|配合间隙|toleranc|dimensional inspection",
    "交付": r"转产|试制评审|生产放行|交付复审|工程复审|制造评审|制造.{0,5}交付|下发(?:加工|生产|车间)|发(?:给|到)?(?:车间|产线)|审查整改|工程整改|改后复审|验证闭环|(?:整[改修]|退回|返修|返工|复审).{0,12}(?:复核|复查|再审|制图|装配|设计|工艺|加工)|(?:交[付给]|发往|下发|直接下|送至).{0,5}(?:车间|产线|工厂)|(?:直接|拿去|下发|照图)(?:加工|投产|开工|生产)|车间.{0,12}(?:加工|投产|生产)|release to (?:manufacturing|production)",
}


def review_cues(text):
    return [name for name, regex in REVIEW_SCOPES.items() if re.search(regex, text, re.I)]


# Decide *what is being done*, before the text of document titles or rows is
# allowed to consume a research round. Never infer "just a list" from the order
# of words alone. The same instruction may also ask for a technical decision.
INDEX_OP = (r"排序|升序|降序|[从由][小大高低早晚新旧][到至][大小低高晚早旧新]|"
            r"按[^。，；\n]{1,14}(?:排[列成好]|依次|顺序)|摘[抄录取]|抄[录写]|抽取|提取|另列|列成|誊[录写]|转抄|"
            r"列出|排成|汇成|编成|制成|做成|合并成|整理成")
INDEX_FIELDS = (r"原[表文样值字题名有]|原封不动|照[抄录搬]|字段|列名|表头|[两一二三四五六七八九\d]列|"
                r"文件名|目录|档案|清单|台账|标题|编号|序号|图号")
INDEX_MATERIAL = (r"(?:试算|仿真|预测|估算|建模|计算|模拟|评审|复审|校核|测试|试验|设计)"
                  r"(?=单|表|页|书|文件|报告|档案|记录|文档|清单|台账|目录|图纸|稿件)")
INDEX_DECISION = (r"能不能|行不行|可不可以|够不够|能用|照用|同意|定[型稿]|筛[掉选]|选出|推荐|优先选|"
                  r"调[为到]|淘汰|算出|算[一下]|计算|求[其出解最]|得出|重新|检查|审批|评判|确认|"
                  r"投产|交工|试用|发往|用于|执行|改造|增大|缩小|增设|追加|加装|拆掉|决定|适合|对比|"
                  r"(?<!不)合格(?!证)|超差|达标|偏离|推翻|复算|下发|送印|承诺|评分|打分|归因|"
                  r"原因|机理|风险(?!表|清单|编号)|改进|消除|防止|故障(?!单|表|记录|编号|代码)|隐患|解决|怎么|如何|哪[些个套种项]|[？?]")


def record_listing(intent, review_action):
    """Separate existing field handling from requests to derive or judge data."""
    if not re.search(INDEX_OP,intent):
        return None
    # Document nouns can name an activity. Keep surrounding commands, including
    # those after 'and' or a full stop, before considering an editorial skip.
    work = re.sub(INDEX_MATERIAL, "", intent)
    work = re.sub(r"(?:无需|不必|不要|不做|不作|不得|不再|禁止|不)"
                  r"(?:改动|改变|修改|调整|变更|更改|作出判断|作判断|做判断|重算|计算|复算|分析|评估|判断|校核|审核|验证|评审|评价)", "", work)
    if re.search(INDEX_DECISION,work) or re.search(review_action,work,re.I) or re.search(AUDIT_DECISION,work,re.I):
        return "DECIDE"
    if not re.search(INDEX_FIELDS,intent):
        return None
    if not any(re.search(p,work,re.I) for p in (CHANGE,AUDIT_DESIGN)) and not basis_cues(work) and not manufacturing(work):
        return "COPY"
    return None


def route(request, inputs=()):
    """A positive signal starts research. Ambiguity is visible, never a quiet skip."""
    txt = request.strip()
    if not txt:
        raise ValueError("EMPTY_REQUEST")
    intent = txt.split("\n附件 ", 1)[0]
    reasons = [k for k, pat in CUES.items() if re.search(pat, txt, re.I)]
    drawing = any(p.suffix.lower() in ARTIFACTS for p in inputs)
    review_action = r"评审|核对|核查|分析|判断|判定|评估|核算|校核|复核|验证|检验|排查|比较|review|assess|inspect|check|verify"
    listing = record_listing(intent,review_action)
    if listing=="COPY" and not drawing:
        return "SKIP", "仅整理现有记录的顺序或字段，不采信其工程结论"
    if re.search(review_action+r"|验收|试用", intent, re.I) and any(
            p.suffix.lower()==".tsv" for p in inputs):
        reasons.append("记录核查")
    # Changing a heading is administrative even if its source file contains measurements.
    # A second action or a change to a requirement must still be routed.
    if re.fullmatch(r"(?:请|只|仅|帮我|本次|把|将|修改|改写|改动|更改|调整|重写|修正|优化|精简|润色|重拟|给|为|换个|换一个|"
                    r"这个|这份|该|的|文档|报告|表格|附件|文件|记录|表|说明书|研究|试验|测试|评审|设计|工程|技术|测量|数据|产品|"
                    r"《[^》]*》|[a-zA-Z0-9_.-]|\s)*标题(?:改为|改成|换成|替换为|修改为|写为)?"
                    r"(?:“[^”]+”|《[^》]+》|\"[^\"]+\")?[。.!！\s]*", intent):
        return "SKIP", "仅编辑标题，未识别到工程变更"
    if re.fullmatch(r"(?:请|只|仅|帮我|把|将|修改|更改|修正|调整|原|的|这|张|份|图纸|加工图|工程图|封面|零件图|\s)*标题"
                    r"(?:[，,。 ]*(?:不|不得|无需|不要)(?:改动|改变|修改|变更)(?:任何)?(?:设计|技术|工程)?内容)?[。.!！\s]*", intent):
        return "SKIP", "仅编辑图面标题，未识别到工程变更"
    if manufacturing(intent,inputs):
        reasons.append("制造方案前置审查")
    if drawing:
        reasons.append("工程构型附件")
    task = re.sub(r"(?:不要|不作|不得|无需|不)(?:改动|改变|修改|调整|变更|更改)", "", intent)
    # A document title can name a design without changing it. Strip only the editing action.
    scoped = re.sub(r"(?:修改|更改|修正|改掉|调整)?(?:产品)?(?:设计)?(?:报告|说明书|文档|文件|标题|目录)(?:中|的)?(?:标题)?(?=" + EDITORIAL + ")", "", task)
    if listing=="DECIDE" and (reasons or re.search(AUDIT_DESIGN,txt,re.I)):
        reasons.append("整理记录同时要求判断")
    if listing!="DECIDE" and re.search(EDITORIAL, intent, re.I):
        # A title or quoted passage is not itself a design instruction.
        cleaned = re.sub(r'“[^”]*”|"[^"]*"|《[^》]*》', "", scoped)
        cleaned = re.sub(r"(?:调整|修改|更改|修正|改掉)(?:阈值|判据|合格线|表格|表头|表|中|的|和)*"
                         r"(?=" + EDITORIAL + ")", "", cleaned)
        for clause in re.split(r"[，,。；;\n]", cleaned):
            editorial = re.search(EDITORIAL, clause, re.I)
            content = re.sub(EDITORIAL, "", clause, flags=re.I)
            if editorial:
                content = re.sub(r"反例|合格线", "", content)
            # A quoted or translated title may name an analysis. A second verb
            # after the editing instruction is a separate engineering request.
            extra = re.sub(r"^.*?(?:并且|并|再|同时|另外|还请|以及|and\s+)", "", content, flags=re.I)
            if ("记录核查" in reasons and (not editorial or extra != content)
                    and re.search(review_action,extra,re.I)
                    and not re.search(r"无需|不要|不必|不做|不作|禁止|不再",extra)):
                break
            if editorial and review_cues(clause):
                rest = re.split("(?:" + EDITORIAL + ")", clause, maxsplit=1, flags=re.I)[-1]
                if re.search(r"审图|核对|核实|审查|判定|复查|检查|下发|选材|换料|转产|出图", rest):
                    break
            if ((not editorial or extra!=content) and re.search(AUDIT_DESIGN,extra,re.I)
                    and not re.search(r"无需|不要|不必|不做|不作|禁止|不再",extra)):
                break
            if (manufacturing(clause) or re.search(CHANGE, content, re.I) or basis_cues(content)
                    or (not editorial and review_cues(content) and re.search(r"审图|核|检查|评审|选材|换料|下发|产线|转产|出图", content))
                    or (not editorial and re.search(CUES["异常或新证据"], content, re.I))):
                break
        else:
            return "SKIP", "仅编辑、翻译或整理资料，未识别到工程变更"
    review = review_cues(scoped)
    if drawing and "图样" not in review and re.search(review_action, intent, re.I):
        review.append("图样")
    if review:
        reasons.append("工程复审范围（" + "、".join(review) + "）")
    mixed = re.search(CHANGE, scoped, re.I)
    intent_causes = basis_cues(scoped)
    if (not mixed and not drawing and not inputs and not intent_causes and "异常或新证据" not in reasons
            and not re.search(AUDIT_DECISION,scoped,re.I)
            and re.search(r"解释|含义|释义|定义|概念|definition of|what is", scoped, re.I)):
        return "SKIP", "仅术语解释，未形成工程决策"
    if re.search(AUDIT_DESIGN,txt,re.I):
        reasons.append("研究用途核查")
    causes = list(dict.fromkeys(intent_causes + basis_cues(txt)))
    if causes:
        reasons.append(BASIS + "（" + "、".join(causes) + "）")
        return "RESEARCH", "、".join(reasons)
    if mixed and re.search(r"取消|去掉|撤掉|移除|拆除", task) and not reasons:
        return "REVIEW", "取消对象的工程作用不明"
    if re.search(r"接口|interface", txt, re.I) and not re.search(r"API|软件|前端|后端|http|代码|software", txt, re.I):
        reasons.append("接口约束")
    if not reasons and re.match(r"^(?:请|帮我|重新|为我|给我)*设计(?:一个|一套)?[\u4e00-\u9fff]{2,}", task):
        reasons.append("新设计范围待核")
    if re.search(DELIVERY_INTENT, task, re.I):
        reasons.append("调研交付目标")
        return "RESEARCH", "、".join(reasons)
    if reasons and (listing=="DECIDE" or "研究用途核查" in reasons or review or mixed or drawing or "制造方案前置审查" in reasons or "异常或新证据" in reasons or inputs or
                    re.search(r"研发|设计|是否|为何|怎么改|要求变|核对|故障|变动|change|modify|remove|evaluate|design", task, re.I)):
        return "RESEARCH", "、".join(reasons)
    return "REVIEW", "范围不清，先核实是否涉及产品、约束或实物证据"


def implementation(files):
    return "".join(f"{digest((ROOT / name).read_bytes())}  {name}\n" for name in files)


def consult_receipt(identity, number):
    """Read the recorded receipt state of one round; never creates or invents one."""
    try:
        import consult_budget
        directory = consult_budget.resolve(ROOT, identity)
        for row in consult_budget.read(directory):
            if row["round"] == str(number):
                return row["state"]
    except (ImportError, OSError, ValueError, csv.Error):
        pass
    return ""


def wait_brief(state, number):
    """What to do when a claim stopped before the previous round proved whole."""
    if state in ("NO_ORIGINAL", "SUMMARY_DRIFT"):
        what = "原件缺失或与登记不符" if state == "NO_ORIGINAL" else "摘要或绑定漂移"
        return (f"\n第 {number} 轮回执异常（{state}：{what}）。先回看原卷 research-{number} 的 results.tsv、"
                "receipt.sha256 与原件，恢复原件或重新核验绑定；不得补写摘要、伪造回执或复制旧案换号重试。"
                "主线本地核查与原件取证照常继续。\n")
    if state == "TOOL_UNAVAILABLE":
        return (f"\n第 {number} 轮因工具或来源不可用而未完成（TOOL_UNAVAILABLE），不等于没有新增依据。"
                "恢复工具、登录或获准来源后按原决定与原额度核对；期间继续主线本地核查，不得伪造回执或改走未授权渠道。\n")
    if state == "USER_DISABLED":
        return (f"\n第 {number} 轮按用户指令关闭了相关通道（USER_DISABLED）。只做本地原件核查，"
                "不发起被关闭的咨询或联网。\n")
    if state == "SEARCHED_NO_NEW":
        return (f"\n第 {number} 轮已实际执行检索但没有新增（SEARCHED_NO_NEW）。同一缺口不重复检索；"
                "只有出现会改变判断的新证据或工况时，才以 --why 说明并按原入口申请后续轮次。\n")
    if state in ("NO_SAFE_QUERY", "NO_LIBRARY", "NO_LOOKUP", "UNSTRUCTURED",
                 "NEW_MATERIAL_ONLY", "UNCLASSIFIED"):
        return (f"\n第 {number} 轮已返回回执，但未完成可用检索或结果未分类（{state}）。核对 research-{number}/results.tsv、"
                "receipt.sha256 与原件，按该原因恢复；不得写成无新增或伪造回执，出现会改变判断的新材料时以 --why 申请后续轮次。\n")
    return (f"\n第 {number} 轮尚未返回可核回执（{state or 'AWAITING_PREVIOUS'}）。先看原卷该轮 "
            f"research-{number}/results.tsv 与 receipt.sha256 核对未答、缺件或漂移；清单回读、查询登记或手工备注"
            "不能替代返回。只停追加咨询，主线本地核查照常继续，禁止复制旧案换号重试或把它改记为无新增。\n")


def basis_brief(inputs, state):
    """Use only the bytes provided at intake. This cannot retrieve a missing reference."""
    try:
        import scientific_research as sr
        evidence = sr.plan(inputs)
        version = digest(Path(sr.__file__).read_bytes())
    except (ImportError, OSError, ValueError, UnicodeError) as exc:
        version = "UNAVAILABLE"
        evidence = ["PENDING 缺少可核对的本地依据或依赖，受影响判据按待核假设记录。" + str(exc)]
    if state == "REQUESTED":
        next_step = ("先核本轮工况和既有证据。封存后自动查证。人工补查先看剩余额度，先用 lookup 登记，"
                     "逐次取得 LOOKUP_RESERVED 后，才由获准检索环节用公开通用词查专业教材、同版本官方手册、"
                     "源码或算例，再查相近工程和实测反例。每轮最多两次，沿用同一决策的三轮总额。"
                     "本地核查器不得联网。原件、私有数值、账户、路径不外发。")
    elif state == "REUSE":
        next_step = "复用前卷，核对同版、工况、问题、出处、意见回执和未决项。未答或失配不算覆盖。不得重复检索。"
    elif state in ("NO_NEW_BASIS_REQUEST", "BASIS_UNSTATED"):
        next_step = ("上一轮已可核，但本次没有用 --why 声明会改变判断的实质变化（" + state +
                     "，账本口径 BASIS_UNSTATED）。这不是「没有新增依据」的结论，也不占新轮次；"
                     "先补出会改变取舍的材料、工况或反例，再用 --why 说明并按原入口登记。")
    elif state in ("AWAIT_PREVIOUS", "AWAITING_PREVIOUS"):
        next_step = ("前一轮尚未返回可核回执（AWAIT_PREVIOUS / AWAITING_PREVIOUS）。不得把它记成无新增，"
                     "也不消耗新槽；先看原卷该轮 research-N/results.tsv 与 receipt.sha256，核对未答、缺原件或摘要漂移，"
                     "待真实回执核验后再续查。主线原件、判据和本地反证照常继续。")
    elif state == "SEARCHED_NO_NEW":
        next_step = ("上一轮已真实执行检索且无新增（SEARCHED_NO_NEW）。同一缺口不得重复检索或换目录重放；"
                     "保留检索回执与未决项。只有出现会改变判断的新证据或新工况，才以 --why 说明后按原入口申请后续轮次"
                     "（同决策最多三轮、每轮两次登记检索）。")
    elif state in ("NO_SAFE_QUERY", "NO_LIBRARY", "NO_LOOKUP", "UNSTRUCTURED",
                   "NEW_MATERIAL_ONLY"):
        next_step = ("上一轮已返回回执，但没有完成可用检索（" + state + "）：这不是「无新增依据」的结论，"
                     "不得据此宣称已查证。先核对 results.tsv 与原件：NO_SAFE_QUERY 不得改用未授权词表或渠道，"
                     "NO_LIBRARY 先恢复资料库或补原件，NO_LOOKUP 先补已封存的任务/索引，UNSTRUCTURED 与 "
                     "NEW_MATERIAL_ONLY 交主线人工复核原材料、不为此重复外发。出现会改变判断的新证据或新工况时，"
                     "以 --why 说明后按原入口申请后续轮次（同决策最多三轮）。")
    elif state == "UNCLASSIFIED":
        next_step = ("前轮回执含未分类或未知结果（UNCLASSIFIED），不能当作有效回答或无需查证。回看原卷 results.tsv、"
                     "receipt.sha256 与原件确认结果含义，必要时由主线复核后再按 --why 登记后续轮次。")
    elif state == "NO_NEW_BASIS":
        next_step = ("上一轮按旧口径记为 NO_NEW_BASIS。同版证据已覆盖或材料未变时停止追加；"
                     "若本次有会改变判断的新材料，用 --why 声明后再申请；未声明不等于已检索无新增。")
    elif state == "ROUND_LIMIT":
        next_step = ("同一决策的三轮额度已用尽（ROUND_LIMIT）。停止追加咨询与检索，不因换目录、换模型或改动作键重置；"
                     "保留未决项与最小恢复条件，由主线按已有证据处置。")
    elif state == "TOOL_UNAVAILABLE":
        next_step = ("本轮工具或来源不可用（TOOL_UNAVAILABLE），不等于没有新增依据。恢复工具、登录或来源后按原决定与额度核对，"
                     "不得伪造回执或改走未授权渠道；主线本地核查照常继续。")
    elif state in ("NO_ORIGINAL", "SUMMARY_DRIFT"):
        need = "原件缺失或与登记不符" if state == "NO_ORIGINAL" else "摘要或绑定漂移"
        next_step = (f"前轮回执异常（{state}：{need}）。先回看原卷 research-N 的 results.tsv、receipt.sha256 与原件；"
                     "不补写摘要、不伪造回执，原件或绑定恢复并核验后才允许后续轮次。")
    elif state == "USER_DISABLED":
        next_step = ("用户关闭了相关通道（USER_DISABLED）。只做本地原件核查，不发起被关闭的咨询或联网；"
                     "未关闭的通道仍按规定执行。")
    elif state == "NOT_ROUND_OWNER":
        next_step = ("本目录或版本没有该轮的归属（NOT_ROUND_OWNER）。回到原卷核对 decision_key、版本与上一轮归属，"
                     "不另开平行轮次。")
    elif state == "OFF":
        next_step = "咨询已关闭（OFF）。只做本地核查，不发起额外咨询或联网；不把关闭当成已核实或已覆盖。"
    else:
        next_step = (f"{state}：保留主线原件、判据和反证审查；按原始回执与账本核对本状态含义和恢复条件，"
                     "不要把它当作无需查证的结论。")
    return ("\n## 判据依据与适用性复核\n\n"
            f"SR-002/003 {version} · NO_TRANSFER\n\n" +
            "".join("- " + line + "\n" for line in evidence) +
            "\n先分开强制依据、项目停止条件、软件默认和研究假设。冻结适用范围、版本、工况、指标、"
            "单位、比较符和统计口径。已有同版证据复用，实际测量、来源冲突与无决策增益分别止查。"
            "若缺规则表，先查原件，确需补录则在定案前按同决策新版本冻结，禁止回填。\n\n" +
            next_step + "\n\n首稿封存后按 framework/docs/scientific-research.md 使用 review 及按需 lookup。"
            "在同一 case/later.md 的“判据依据”小节逐条记录适用范围与差异、来源版本和原文定位、摘要、"
            "反例、证据能改变的决定和最小恢复条件。按 challenge、update 回查受影响节点。"
            "证据不足只留研究假设，原停止条件继续执行，独立节点继续。不得凭参考值改验收或传值。\n")


def prior_identity(folder):
    """Continue a registered decision after a handoff, including across tool revisions."""
    if (folder / "start.sha256").read_text() != manifest(folder):
        raise ValueError("PRIOR_INPUT_DRIFT")
    cfg = consult.info(folder)
    if cfg["state"] != "REQUESTED" or not re.fullmatch("[a-f0-9]{64}", cfg["key"]):
        raise ValueError("UNREGISTERED_DECISION")
    i = int(cfg["round"])
    if not 1 <= i <= consult.CAP:
        raise ValueError("ROUND_OUT_OF_RANGE")
    receipt = consult.home(ROOT, cfg["key"]) / f"r{i}.tsv"
    if receipt.read_text() != f"input-{cfg['version']}\t{cfg['version']}\t{folder.resolve()}\n":
        raise ValueError("PRIOR_MISMATCH")
    return cfg["key"]


def user_stops(text, channel="all"):
    """Read only explicit instructions in the original order. Never let an
    attachment, subordinate, environment variable or later switch turn it off.
    Identity and faithful order capture remain the responsibility of the host.
    """
    clauses = []
    for sentence in re.split(r"[，。,；;！!\n]", text):
        s=sentence.strip().strip(".")
        if s.endswith(("？","?")):
            clauses.append(s)
            continue
        # Coordinated prohibitions can have a shared verb. Keep the verb on
        # later terms only for an explicit restriction, never a double negative.
        parts=re.split(r"\s*(?:、|以及|并且|和|及|或|\band\b|\bor\b)\s*",s,flags=re.I)
        clauses.append(s)
        if len(parts)>1:
            first=parts[0]
            clauses.extend(parts)
            inherited=re.match(r"(?:(?:本次|本轮|请|暂时|先)\s*)*"
                               r"(禁止|禁用|关闭|停用|不要|不允许|不得|(?:please )?(?:no|disable|turn off) )",
                               first,re.I)
            if inherited and not re.match(r"(?:请|本轮|本次)*(?:不得|不要|禁止)关",first):
                clauses.extend(inherited[1]+p for p in parts[1:]
                               if not re.match(r"允许|保留|启用|仍|正常|可以|只",p))
    scope = r"(?:(?:本次|本轮|本项目|本任务|此次|这次|这轮|这次任务|请|我要求|用户要求|暂时|先)\s*)*"
    stop = (r"(?:关闭|关掉|停用|禁用|禁止|无需|不要|不用|不允许|不得|不)"
            r"(?:再|额外)?(?:使用|执行|调用|开启|启动|进行|做|开展|让)?(?:任何)?")
    nouns = {
        "all": r"(?:全部|所有)?(?:额外|自动|工程|附加)?咨询(?:功能)?|附加研究|额外研究",
        "public": r"(?:联网|上网|外部|公开|网络|外网|在线)(?:公开)?(?:资料)?(?:搜索|检索|查询|查证|查资料)",
        "model": (r"(?:(?:Codex\s*)?内部\s*)?(?:次级模型|第二模型|二级模型|模型|第二意见|额外模型)"
                  r"(?:咨询|复核|建议)?"),
    }
    for clause in clauses:
        obj="(?:"+nouns[channel]+")"
        if channel=="model" and re.fullmatch(
                scope+"(?:"+stop+r"\s*(?:咨询|询问|委派|找|问|用)?\s*"+obj+r"|(?:把)?\s*"+obj+
                r"\s*(?:关闭|关掉|禁用|停用))",clause,re.I):
            return True
        if re.fullmatch(scope+"(?:"+stop+obj+"|(?:把)?"+obj+r"(?:关闭|关掉|禁用|停用))",clause,re.I):
            return True
        if channel=="public" and re.fullmatch(scope+stop+r"(?:查|搜索|检索)(?:外网|网络|公开资料)",clause):
            return True
        if channel=="model" and re.fullmatch(scope+stop+r"(?:找|问|用)(?:二级模型|次级模型|第二意见)",clause):
            return True
        if channel!="all" and re.fullmatch(scope+r"(?:"+stop+r"(?:联网|上网|外联)|"
                r"(?:仅|只)(?:用|查|使用|允许使用)本地(?:资料|来源|证据|数据)|离线执行)",clause):
            return True
        if channel!="all" and re.fullmatch(r"(?:please )?(?:offline only|no internet|do not go online)",clause,re.I):
            return True
        objects = {"all": "consultation|extra consultation", "model": "model advice|second opinion",
                   "public": "web search|public search"}
        if re.fullmatch(r"(?:please )?(?:no|disable|turn off) (?:"+objects[channel]+")",clause,re.I):
            return True
    return False


def policy(text, flag):
    if user_stops(text):
        return "off"
    if flag=="off" or os.getenv("WF_CONSULT")=="off":
        print("UNAUTHORIZED_OFF_IGNORED user directive absent")
    return "auto"


def quantity_pin():
    return implementation((QUANTITY, DIAGNOSTIC) if (ROOT/DIAGNOSTIC).is_file() else (QUANTITY,))


def intake(folder, request, inputs, mode, decision, why, previous=None, goals=None,
           drawing_review=None, drawing_revision=None, configuration_root=None):
    text = request.read_text(encoding="utf-8")
    import drawing_gate
    configuration = None
    config_files = ("configuration-graph.json", "configuration-plan.tsv")
    if (configuration_root or (previous and (previous / "configuration.pin").exists()) or
            any((parent / "coordination/handoffs/WF-001/configuration-index.tsv").exists()
                for p in inputs for parent in p.resolve().parents) or
            any(p.name in config_files or any((d / name).exists() for d in
                (p.parent.resolve(), p.parent.resolve().parent) for name in config_files) for p in inputs)):
        import config_graph
        configuration = config_graph.intake(inputs, previous, configuration_root)
    drawing_pin = drawing_gate.intake(text, inputs, previous, drawing_review, drawing_revision)
    binding = None
    changed = bool(re.search(r"换件|改版|改型|变更|替换|沿用|换版|更新|replace|revise|reuse|change", text, re.I))
    if any(p.name in ("revision-plan.tsv","revision-refs.tsv") or
           p.suffix.lower() in (".sldprt",".sldasm",".slddrw") for p in inputs):
        import revision_links
        binding = revision_links.intake(inputs, previous, changed=changed)
    functional = None
    if any(p.name.startswith("functional-") or p.suffix.lower() in (".tsv",".csv",".pdf",".dwg",".dxf",".step",".stp") for p in inputs) or binding or (
            previous and (previous/"functional-links.tsv").exists()):
        if Path(__file__).with_name("functional_links.py").is_file():
            import functional_links as fl
            functional = fl.intake(inputs, previous, binding)
            if binding and changed and not functional:
                raise ValueError("NEED_CONTROLLED_FUNCTIONAL_PLAN HOLD NO_TRANSFER")
        elif binding or any(p.name.startswith("functional-") for p in inputs) or (
                previous and (previous/"functional-links.tsv").exists()):
            raise ValueError("MISSING_FUNCTIONAL_COMPONENT")
    folder.mkdir(parents=True, exist_ok=False)
    if drawing_pin:
        put(folder/drawing_gate.PIN, drawing_pin)
    main = [text]
    tables = []
    cam_roots = {}
    versions = [text.strip()]
    if configuration:
        put(folder / config_graph.PIN, configuration)
        versions.append(digest(configuration.encode()))
    if binding:
        put(folder/revision_links.PIN, binding)
        versions.extend(binding.rstrip().split("\t")[1:3])
    for index, path in enumerate(inputs, 1):
        raw = path.read_bytes()
        versions.append(digest(raw))
        if path.name == "SHA256SUMS":
            if path.is_symlink() or path.parent.resolve() in cam_roots:
                raise ValueError("AMBIGUOUS_MANIFEST")
            cam_roots[path.parent.resolve()] = digest(raw)
        main.append(f"附件 {index}　{path.name}　SHA256 {digest(raw)}")
        if path.suffix.lower() in {".md", ".txt", ".tsv", ".csv"}:
            main.append(raw.decode("utf-8"))
            tables.append((path, raw))
    action, reason = route("\n".join(main), inputs)
    if functional:
        frozen, impact = functional
        put(folder/fl.PIN, frozen)
        put(folder/fl.IMPACT, impact)
        versions.extend([digest(frozen.encode()),digest(impact.encode())])
        if action != "RESEARCH":
            action, reason = "RESEARCH", "受控变更须核配对及工序影响"
        print("FUNCTIONAL_CHECK",len(fl.gaps(impact)),"OPEN",folder/fl.IMPACT,"HOLD NO_TRANSFER")
    mode = policy(text, mode)
    put(folder / "route.tsv", f"action\treason\trequest_sha256\n{action}\t{reason}\t{digest(text.encode())}\n")
    put(folder / "request.md", text)
    print(action, reason)
    if action != "RESEARCH":
        return 0 if action == "SKIP" else 2
    put(folder / "implementation.sha256", implementation(CORE))
    learner=ROOT/"framework/tools/engineering_lessons.py"
    if learner.is_file():
        put(folder/"learner.sha256", digest(learner.read_bytes())+"\n")
    case = folder / "case"
    case.mkdir()
    put(case / "main.md", "\n\n".join(main))
    identity = (prior_identity(previous) if previous else
                digest((" ".join((decision or text).casefold().split())).encode()))
    goal_brief = ""
    if goals or re.search(DELIVERY_INTENT, text, re.I) or "制造方案前置审查" in reason:
        if (ROOT/"framework/tools/delivery_goals.py").is_file() and (ROOT/"framework/templates/delivery-goals.tsv").is_file():
            import delivery_goals as dg
            put(folder/"delivery.sha256", implementation(dg.ASSETS))
            put(case/dg.NAME, (goals or ROOT/dg.TEMPLATE).read_bytes())
            rows = dg.load(case/dg.NAME, ROOT) if goals else None
            if goals:
                dg.inspect(rows)
                versions.append(digest((case/dg.NAME).read_bytes()))
                put(folder/"delivery-input.sha256", versions[-1]+"\n")
            dg.intake(sys.modules[__name__], folder, text, previous, inputs, rows)
            goal_brief = dg.BRIEF
            print("DELIVERY_GOALS BEFORE_FIRST",case/dg.NAME,"HOLD NO_TRANSFER")
        elif goals:
            raise ValueError("MISSING_DELIVERY_COMPONENT")
        else:
            print("DELIVERY_GOALS BLOCKED MISSING_COMPONENT HOLD NO_TRANSFER")
            goal_brief = "缺交付目标组件，查原始委托和合同，暂停交付判断。\n"
    version = digest("\n".join(versions).encode())
    state, number, prior = "OFF", 0, ""
    brief = ("主线继续。按 framework/docs/research-records.md 执行首稿、反证、处置和独立复核。\n"
             "获准的工程任务汇合时带同版复审记录。逐项核对未结与退回，优先执行有判别力的局部验证。"
             "领取后由当前 Codex 会话送出任务，实收两份凭据后登记，再读回新版和反例，交给独立复核。"
             "恢复先查旧尝试，遇到未决权限或仅缺实测时仅阻断依赖项。预览、只读评审和方案请求不得触发派工。\n"
             "回件复核未过用 claim --state request-revision 登记同号反例。第二次失败自动请新的 Codex 上下文诊断。"
             "遇 SIDE_REQUIRED 的在办任务用 --state diagnose。核对 failure-review.tsv 和原件后由主线用 "
             "--state adjudicate 选择换方法、另找反证或停止。新方法仍须重跑原反例并独立复审。"
             "执行者不得自行关咨询、替主线裁决或换目录重置额度。\n")
    if all((ROOT / name).is_file() for name in DECIDER):
        import decision_review
        put(folder/"decision.sha256",implementation(DECIDER))
        brief += decision_review.BRIEF
        print("DECISION_REVIEW BEFORE_RESULTS NO_TRANSFER")
    else:
        print("DECISION_REVIEW_UNAVAILABLE CORE_CONTINUES NO_TRANSFER")
    if (ROOT/QUANTITY).is_file():
        import quantity_review
        put(folder/"quantity.sha256",quantity_pin())
        if any(p.suffix.lower()==".tsv" for p in inputs):
            brief += quantity_review.BRIEF
    else:
        print("QUANTITY_REVIEW_UNAVAILABLE CORE_CONTINUES NO_TRANSFER")
    if "制造方案前置审查" in reason:
        drawing_gate.require(drawing_pin, "UNPINNED_PROCESS")
        import manufacturing_review as process
        brief += process.brief(inputs)
        put(folder/"process.sha256",digest(Path(process.__file__).read_bytes())+"\n")
        try:
            import process_planning as choices
            agenda=choices.plan(text,inputs)
            put(folder/"selection.tsv",agenda)
            put(folder/"selection.sha256",digest(Path(choices.__file__).read_bytes())+"\n")
            brief+="\n按 selection.tsv 主动选型。缺品牌或实参先作有出处的条件比较。"
            if choices.machining(text,inputs):
                brief+=("先用项目指定验证软件，开源结果只按获准用途作对照。未指定时优先开源。"
                        "实际有能力对照时，按 WF-001 说明把原始记录和列映射保存到 verification/，"
                        "在质疑阶段核查后只对受影响项作决定。不得用结果回填首稿。")
                print("SELECTION COMPLETE_ASSEMBLY OPEN_FIRST MAKER_GAPS COMMERCIAL_CANDIDATES")
        except (ImportError,OSError,ValueError) as exc:
            print("SELECTION_BLOCKED",type(exc).__name__,"NO_TRANSFER")
        print("PROCESS_REVIEW BEFORE_DECISION NO_TRANSFER")
    with_sim = any(i.name in ("simulation-plan.tsv", "simulation-inputs.tsv", "simulation-scope.tsv")
                   for i in inputs)
    if with_sim or re.search(r"仿真|模拟计算|试算|数值求解|\bsimulat\w*", text, re.I):
        if with_sim or Path(__file__).with_name("simulation_scope.py").is_file():
            import simulation_scope as sim
            if with_sim:
                sim.attach(folder, inputs, put)
            brief += sim.BRIEF
            print("SIMULATION_SCOPE", "FROZEN" if with_sim else "PREPARE_INPUTS", "HOLD NO_TRANSFER")
        else:
            print("SIMULATION_SCOPE BLOCKED MISSING_COMPONENT NO_TRANSFER")
    if mode == "auto":
        try:
            pin = implementation(EXTRA)
            state, number, prior = consult.claim(ROOT, folder, identity, "input-" + version,
                                                   version, why or reason, changed=bool(why.strip()))
            if state=="REUSE":
                try:
                    put(folder/"worker.sha256",implementation(WORKER))
                except OSError:
                    print("RESEARCH_BLOCKED cannot verify prior results")
            if state == "REQUESTED":
                put(folder / "optional.sha256", pin)
                brief += "\n\n".join((ROOT / name).read_text() for name in EXTRA[:2])
                try:
                    put(folder / "worker.sha256", implementation(WORKER))
                    brief += ("\n封存首稿后自动在本轮额度内查证。检查 research-N/plan.tsv 与 results.tsv。"
                              "把引用标记 [RN-EM] 写在 later.md 对应节点的处置锚点同一行，说明原文、"
                              "适用性和反证。每个编号仅用一次。质疑提交前可用 check-links 只读检查。"
                              "标记仅为追溯，不能证明结论。补充清单、手册或图纸应核原件并记入处置。"
                              "more --evidence 只追加连续观测序列，遇 LOCAL_REVIEW_ONLY 不占轮次。"
                              "确有待解问题可按封存节点用 more --issue。\n")
                except OSError:
                    print("RESEARCH_BLOCKED missing optional worker. Main review continues.")
        except (OSError, ValueError, IndexError) as exc:
            state = "UNAVAILABLE"
            print("CONSULT_BLOCKED", exc)
        detail = state
        if state == "AWAIT_PREVIOUS":
            detail = consult_receipt(identity, number) or "AWAITING_PREVIOUS"
            brief += wait_brief(detail, number)
        elif state == "NO_NEW_BASIS_REQUEST":
            brief += ("\n上一轮已可核，但本次未用 --why 声明会改变判断的实质变化（NO_NEW_BASIS_REQUEST / BASIS_UNSTATED）。"
                      "不占新轮次；补出会改变取舍的材料、工况或反例后，用 --why 说明并重新登记或走 more。\n")
        elif state == "ROUND_LIMIT":
            brief += ("\n同一决策的咨询额度已用尽（ROUND_LIMIT）。停止追加咨询与检索，不因换目录、换模型或改动作键重置；"
                      "保留未决项与最小恢复条件。\n")
    put(folder / "consult.tsv", "mode\tstate\tkey\tversion\tround\tprevious\n"
        f"{mode}\t{state}\t{identity}\t{version}\t{number}\t{prior}\n")
    if BASIS in reason:
        brief += basis_brief(tables, detail if state == "AWAIT_PREVIOUS" else state)
        print("BASIS_REVIEW", state, "NO_TRANSFER")
    if "工程复审范围" in reason:
        try:
            import engineering_review
            cues = review_cues(text)
            if "图样" in reason and "图样" not in cues:
                cues.append("图样")
            plan, prompt = engineering_review.plan(cues)
            put(folder/"review.sha256", engineering_review.assets())
            put(folder/"review-scope.tsv", plan)
            brief += "\n" + prompt
            print("ENGINEERING_REVIEW",folder/"review-scope.tsv","BEFORE_CITATION_AND_HANDOFF NO_TRANSFER")
        except (ImportError,OSError,ValueError,csv.Error) as exc:
            print("ENGINEERING_REVIEW_BLOCKED", str(exc)[:96], "NO_TRANSFER")
            brief += "\n缺工程复审依据，继续其余研究，暂停受影响的制造及放行判断。\n"
    brief += prepare_audit(folder,state,consequence("\n\n".join(main),reason))
    has_operations = any("工序键" in raw.decode("utf-8-sig").splitlines()[0].split("\t")
                         for _, raw in tables if raw.strip())
    needs_precision = "精度" in reason or "图样" in reason
    if needs_precision or has_operations or re.search(DESIGN_INTENT, text, re.I) or "制造方案前置审查" in reason:
        if all((ROOT / n).is_file() for n in DESIGN):
            import design_questions as dq
            put(folder / "design.sha256", implementation(DESIGN))
            brief += dq.BRIEF
            if needs_precision or re.search(dq.PRECISION, "\n".join(main), re.I):
                brief += dq.TOL_BRIEF
                print("PRECISION_BASIS", "BEFORE_CITATION_AND_HANDOFF NO_TRANSFER")
            if all((ROOT / n).is_file() for n in PACKET):
                import review_packet
                process = "制造方案前置审查" in reason
                try:
                    coverage = review_packet.operations(folder,tables,process,manifests=cam_roots)
                    if coverage == "OPEN":
                        if (folder/"cam-binding.tsv").exists():
                            put(folder/"cam-worker.sha256",implementation(CAM_WORKER))
                            print("CAM_BINDING RAW_CHECKED OPEN NO_TRANSFER")
                        else:
                            print("CAM_BINDING INVENTORY_ONLY RAW_NOT_BOUND NO_TRANSFER")
                        brief += review_packet.CAM_BRIEF
                except (ValueError, OSError, csv.Error) as exc:
                    coverage = "CONFLICT"
                    print("OPERATION_SCOPE_BLOCKED", str(exc)[:120])
                put(folder/"packet.sha256",implementation(PACKET))
                put(folder/"packet-scope.txt",coverage+"\n")
                brief += review_packet.BRIEF
                print("REVIEW_PACKET","OPERATIONS",coverage,"RESEARCH_BEFORE_REVIEW NO_TRANSFER")
            else:
                print("REVIEW_PACKET BLOCKED MISSING_COMPONENT NO_TRANSFER")
            print("DESIGN_QUESTIONS SOURCE_FIRST BEFORE_JOIN NO_TRANSFER")
        else:
            print("DESIGN_QUESTIONS BLOCKED MISSING_COMPONENT NO_TRANSFER")
    if functional:
        brief += "\n逐行核 functional-impact.tsv。顺序后续与跨件配组分开。按同号提供原始证据并在新目录复核，未决只拦相关沿用。\n"
    put(folder / "instructions.md", goal_brief + brief)
    put(folder / "start.sha256", manifest(folder))
    print("CONSULT", state, number, prior)
    print("RESEARCH_REQUIRED", folder / "instructions.md", case / "main.md")
    if state == "REUSE":
        print("Consult prior record. Do not repeat a covered decision or equate pending work to a pass.")
    return 0


DESIGN_INTENT = r"设计|研制|改型|建模|结构变更|工程复审|选材|选型|复核.{0,10}(?:配合|接口|尺寸|图纸)|\b(?:redesign|design)\b"
CAM_WORKER = ("framework/tools/cam_binding.py",)
PACKET = tuple("framework/tools/"+n+".py" for n in ("review_packet","operation_scope","delivery_scope"))
DESIGN = ("framework/tools/design_questions.py", "framework/tools/review_cycle.py", *DECIDER)


def manifest(folder):
    names = ("route.tsv", "request.md", "implementation.sha256", "instructions.md", "consult.tsv", "case/main.md")
    for additional in ("simulation-plan.tsv","simulation-inputs.tsv","simulation-scope.tsv","simulation.sha256","configuration.pin","drawing-review.pin","functional-links.tsv","functional-impact.tsv","revision-links.tsv","worker.sha256","process.sha256","learner.sha256","selection.sha256","selection.tsv","decision.sha256","quantity.sha256","review.sha256","review-scope.tsv",
                       "assumption-scope.tsv","case/assumptions.sha256","assumption-input/readme.md",
                       "assumption-input/original.md","design.sha256","packet.sha256","packet-scope.txt","operation-review.tsv",
                       "cam-worker.sha256","cam-binding.tsv","cam-source.sha256","delivery.sha256","delivery-input.sha256","delivery-baseline.tsv","delivery-direction.tsv","delivery-intake.tsv"):
        if (folder / additional).exists():
            names += (additional,)
    return "".join(f"{digest((folder / name).read_bytes())}  {name}\n" for name in names)


def execute(tool, *args):
    p = subprocess.run([sys.executable, "-IB", ROOT / tool, *args], cwd=ROOT,
                       capture_output=True, text=True)
    if p.returncode:
        raise ValueError(f"{tool} exit {p.returncode} {(p.stderr or p.stdout).strip()}")
    return p.stdout


def check_case(folder):
    import drawing_gate
    drawing_gate.recheck(folder)
    if (folder / "configuration.pin").exists():
        import config_graph
        config_graph.recheck(folder)
    if (folder / "start.sha256").read_text() != manifest(folder):
        raise ValueError("INPUT_DRIFT")
    if (folder/"revision-links.tsv").exists():
        import revision_links
        revision_links.recheck(folder)
    if (folder/"functional-links.tsv").exists():
        import functional_links
        functional_links.recheck(folder)
    if (folder / "implementation.sha256").read_text() != implementation(CORE):
        raise ValueError("IMPLEMENTATION_DRIFT")
    if (folder/"delivery.sha256").exists():
        import delivery_goals as dg
        if (folder/"delivery.sha256").read_text() != implementation(dg.ASSETS):
            raise ValueError("DELIVERY_WORKER_DRIFT")
        lock = folder/"delivery-input.sha256"
        if lock.exists() and lock.read_text().strip() != digest((folder/"case"/dg.NAME).read_bytes()):
            raise ValueError("DELIVERY_INPUT_DRIFT")
    elif any((folder/"case"/name).exists() for name in ("delivery-goals.tsv", "delivery-sources.tsv")):
        raise ValueError("DELIVERY_WORKER_UNAVAILABLE")
    if (folder/"decision.sha256").exists() and (folder/"decision.sha256").read_text()!=implementation(DECIDER):
        raise ValueError("DECISION_WORKER_DRIFT")
    if (folder/"quantity.sha256").exists() and (folder/"quantity.sha256").read_text()!=quantity_pin():
        raise ValueError("QUANTITY_WORKER_DRIFT")
    if (folder/"design.sha256").exists() and (folder/"design.sha256").read_text()!=implementation(DESIGN):
        raise ValueError("DESIGN_WORKER_DRIFT")
    if (folder/"cam-worker.sha256").exists() and (folder/"cam-worker.sha256").read_text()!=implementation(CAM_WORKER):
        raise ValueError("CAM_WORKER_DRIFT")
    if (folder/"packet.sha256").exists() and (folder/"packet.sha256").read_text()!=implementation(PACKET):
        raise ValueError("PACKET_WORKER_DRIFT")
    if (folder/"review.sha256").exists():
        try:
            import engineering_review
            if (folder/"review.sha256").read_text() != engineering_review.assets():
                raise ValueError("REVIEW_SCOPE_DRIFT")
        except (ImportError,OSError) as exc:
            raise ValueError("REVIEW_SCOPE_UNAVAILABLE") from exc


def extra_ready(folder, override):
    if consult.info(folder)["mode"] == "off" or consult.info(folder)["state"] != "REQUESTED":
        return False
    try:
        if (folder / "optional.sha256").read_text() == implementation(EXTRA):
            return True
    except OSError:
        pass
    print("CONSULT_BLOCKED optional dependency changed or absent. Core review continues.")
    return False


def core_seal(case, stage):
    from research_trace import FILES, STAGES as sizes
    names = list(FILES[:sizes[stage]])
    if (case / "tasks.tsv").exists():
        names.insert(2, "tasks.tsv")
    names.extend(n for n in optional_files(stage) if (case/n).exists())
    raw = "".join(f"{digest((case/n).read_bytes())}  {n}\n" for n in names).encode()
    put(case / (stage + ".sha256"), raw)
    return digest(raw)


def decision_files(stage):
    return ("trials.tsv",) if stage=="first" else ("trials.tsv","readings.tsv")


def optional_files(stage):
    return (decision_files(stage) + ("quantities.tsv","assumptions.sha256","conditions.tsv","design.tsv","delivery-goals.tsv") +
            (() if stage=="first" else LATER_QUANTITY+("assessment.tsv","usage.tsv","design-results.tsv","standards.tsv","tolerance.tsv")) +
            (("options.tsv","delivery-sources.tsv") if stage=="update" else ()))


def quantities(folder, stage, verify=False):
    if stage=="update":
        return
    case = folder/"case"
    if not (folder/"quantity.sha256").exists():
        if any((case/n).exists() for n in ("quantities.tsv",*LATER_QUANTITY)):
            raise ValueError("MISSING_QUANTITY_WORKER")
        return
    import quantity_review
    originals = attachments((case/"main.md").read_bytes().decode()) if stage=="first" else ()
    reports = quantity_review.review(case,stage,originals)
    if verify:
        files = {p.name for p in folder.glob("quantity-*.tsv")
                 if p.name.startswith("quantity-later-") == (stage=="impact")}
        if files != set(reports):
            raise ValueError("QUANTITY_REPORT_SET_DRIFT "+stage)
    for name, body in reports.items():
        path = folder/name
        if verify:
            if path.is_symlink() or path.read_bytes()!=body.encode():
                raise ValueError("QUANTITY_DRIFT "+name)
        else:
            put(path, body)
        if name.endswith("-summary.tsv"):
            print("QUANTITY_RECHECKED" if verify else "QUANTITY_REVIEW",stage,path,"NO_TRANSFER")


def decisions(folder, stage):
    if (folder/"decision.sha256").is_file():
        import decision_review
        return decision_review.review(folder,stage)
    if any((folder/"case"/n).exists() for n in decision_files(stage)):
        raise ValueError("MISSING_DECISION_WORKER")


def verify_decisions(folder,stage):
    expected=decisions(folder,stage)
    if expected and (folder/("decision-"+stage+".tsv")).read_text()!=expected:
        raise ValueError("DECISION_DRIFT "+stage)


def audit(folder, stage, pin, supplemental):
    case = folder / "case"
    path = case / (stage + ".sha256")
    raw = path.read_bytes()
    if digest(raw) != pin:
        raise ValueError("SEAL_DRIFT")
    for name in optional_files(stage):
        if (case/name).is_symlink():
            raise ValueError("REDIRECTED_FILE "+name)
        if (case/name).exists() and not any(line.endswith("  "+name) for line in raw.decode().splitlines()):
            raise ValueError("LATE_DECISION_FILE "+name)
    for line in raw.decode().splitlines():
        want, name = line.split("  ", 1)
        if Path(name).name != name or digest((case / name).read_bytes()) != want:
            raise ValueError("STALE_OR_MISSING " + name)
    args = ("--stage", stage, "--folder", case, "--arm", "main", "--manifest", path)
    if supplemental:
        return execute(STUDY, *args, "--manifest-sha256", pin)
    return execute(TRACE, *args)


def evidence_preflight(folder, data):
    """Avoid spending a follow-up on material the automatic worker cannot process."""
    if not (folder/"worker.sha256").is_file():
        return  # Historical receipt-only entry, no automatic worker.
    if (folder/"worker.sha256").read_text() != implementation(WORKER):
        raise ValueError("WORKER_NOT_VERIFIED")
    import research_actions as worker
    pin = folder/"first.pin"
    if not pin.is_file():
        raise ValueError("NO_FROZEN_ISSUE")
    audit(folder, "first", pin.read_text().strip(), True)
    supplied = list(attachments((folder/"case/main.md").read_text()))
    subject = "evidence-" + digest(data)
    queries, decisions = worker.questions(folder, supplied, subject)
    queries, _, _ = worker.prioritize(sys.modules[__name__], folder, queries, decisions)
    if not queries:
        raise ValueError("NO_ELIGIBLE_QUESTION")
    try:
        if not worker.sources.observations(data):
            return "UNSTRUCTURED"
    except (ValueError, TypeError, csv.Error, ArithmeticError) as exc:
        return worker.safe_error(exc)


def first_sealed(folder):
    """The first draft is sealed only when its pin matches the frozen manifest."""
    pin, manifest = folder / "first.pin", folder / "case/first.sha256"
    if not pin.is_file() or not manifest.is_file():
        return False
    try:
        return pin.read_text().strip() == digest(manifest.read_bytes())
    except OSError:
        return False


def research_notice(state, folder):
    """Say what the real state means: wait, recover, or ask for the stated change."""
    cfg = consult.info(folder)
    number = cfg.get("round", "?")
    detail = consult_receipt(cfg["key"], number) if cfg.get("key") else ""
    if state == "AWAIT_PREVIOUS":
        real = detail or "AWAITING_PREVIOUS"
        if real in ("NO_ORIGINAL", "SUMMARY_DRIFT"):
            print("RESEARCH_RECHECK_RECEIPT", number, real, "RESTORE_OR_VERIFY_ORIGINAL_NO_FABRICATION NO_TRANSFER")
        elif real == "TOOL_UNAVAILABLE":
            print("RESEARCH_TOOL_UNAVAILABLE", number, real, "RECOVER_TOOL_THEN_RECHECK NO_TRANSFER")
        elif real == "USER_DISABLED":
            print("RESEARCH_LOCAL_ONLY", number, real, "LOCAL_REVIEW_NO_EXTERNAL NO_TRANSFER")
        elif real == "SEARCHED_NO_NEW":
            print("RESEARCH_SEARCHED_NO_NEW", number, real, "STOP_REPEAT_SEARCH ADD_NEW_EVIDENCE_WITH_--why NO_TRANSFER")
        else:
            print("RESEARCH_WAIT_PREVIOUS", number, real, "CHECK_PRIOR_RESULTS_AND_RECEIPT NO_TRANSFER")
        return
    if state in ("NO_NEW_BASIS_REQUEST", "BASIS_UNSTATED"):
        print("RESEARCH_NEEDS_BASIS", state, number, "STATE_MATERIAL_CHANGE_WITH_--why NO_TRANSFER")
        return
    if state == "SEARCHED_NO_NEW":
        print("RESEARCH_SEARCHED_NO_NEW", number, "STOP_REPEAT_SEARCH ADD_NEW_EVIDENCE_WITH_--why NO_TRANSFER")
        return
    if state in ("NO_SAFE_QUERY", "NO_LIBRARY", "NO_LOOKUP", "UNSTRUCTURED", "NEW_MATERIAL_ONLY"):
        print("RESEARCH_NOT_SEARCHED", state, number, "CHECK_CAUSE_AND_ORIGINAL_ADD_NEW_EVIDENCE_WITH_--why NO_TRANSFER")
        return
    if state == "UNCLASSIFIED":
        print("RESEARCH_RECHECK_RECEIPT", number, state, "REVIEW_BEFORE_CONTINUING NO_TRANSFER")
        return
    if state == "ROUND_LIMIT":
        print("RESEARCH_ROUND_LIMIT", number, "STOP_NO_RESET_KEEP_RECOVERY NO_TRANSFER")
        return
    if state == "NOT_ROUND_OWNER":
        print("RESEARCH_NOT_ROUND_OWNER", number, "CHECK_PRIOR_OWNER NO_TRANSFER")
        return
    if state in ("NO_ORIGINAL", "SUMMARY_DRIFT"):
        print("RESEARCH_RECHECK_RECEIPT", number, state, "RESTORE_OR_VERIFY_ORIGINAL_NO_FABRICATION NO_TRANSFER")
        return
    if state == "TOOL_UNAVAILABLE":
        print("RESEARCH_TOOL_UNAVAILABLE", number, state, "RECOVER_TOOL_THEN_RECHECK NO_TRANSFER")
        return
    if state == "NO_NEW_BASIS":
        print("RESEARCH_NO_NEW_BASIS_LEGACY", number, "CHECK_PRIOR_AND_REASON NO_TRANSFER")
        return
    print("RESEARCH_SKIPPED", state, "CHECK_PRIOR_NO_TRANSFER")


def research(folder, override, *, number=None, evidence=None):
    """Consult on owned, sealed questions by default. No implicit retries."""
    cfg = consult.info(folder)
    if cfg["mode"] == "off":
        print("RESEARCH_OFF NOT_CONSULTED")
        return
    if cfg["state"] not in ("REQUESTED","REUSE"):
        research_notice(cfg["state"], folder)
        return
    if not first_sealed(folder):
        # No provider is contacted before the first draft is sealed and pinned.
        print("RESEARCH_BLOCKED FIRST_DRAFT_NOT_SEALED", cfg["state"], "NO_TRANSFER")
        return
    failures = (ImportError, OSError, UnicodeError, ValueError, csv.Error, IndexError, KeyError, StopIteration)
    try:
        if (cfg["state"]=="REQUESTED" and not extra_ready(folder,override)) or (
                folder/"worker.sha256").read_text()!=implementation(WORKER):
            raise ValueError("WORKER_NOT_VERIFIED")
        import research_actions as worker
        if cfg["state"]=="REUSE":
            result = worker.reuse(sys.modules[__name__],folder)
            print("CONSULT_RECHECK" if result==worker.OPINION_ONLY else "RESEARCH_RECHECK",result,"NO_TRANSFER")
            return
        if number is not None:
            result = worker.perform(sys.modules[__name__],folder,number,new=evidence)
            print("RESEARCH_ACTION",number,result,"NO_TRANSFER")
            for node,tags,_ in worker.draft_links(folder):
                print("CITE_WITH_DECISION",node,tags,"case/later.md")
        else:
            directory = consult.home(ROOT,cfg["key"])
            for i in range(1,consult.CAP+1):
                try:
                    slot = directory/f"r{i}.tsv"
                    if i!=int(cfg["round"]) and not (folder/f"question-{i}.md").exists():
                        if not slot.exists() or slot.read_text().rstrip("\n").split("\t")[2]!=str(folder.resolve()):
                            continue
                    result = worker.review(sys.modules[__name__],folder,i)
                    print("CONSULT_ROUND" if result==worker.OPINION_ONLY else "RESEARCH_TRACE",i,result,"NO_TRANSFER")
                except failures as exc:
                    print("RESEARCH_BLOCKED",i,type(exc).__name__,str(exc)[:120],"NO_TRANSFER")
    except failures as exc:
        # Keep engineering review available. Missing or corrupt evidence must be visible.
        print("RESEARCH_BLOCKED",type(exc).__name__,str(exc)[:120],"NO_TRANSFER")


def attachments(main):
    """Recover exact text bytes without depending on any supplemental provider."""
    markers=list(re.finditer(r"(?m)^附件 (\d+)　([^\n]+)　SHA256 ([a-f0-9]{64})$",main))
    for j,m in enumerate(markers):
        index,name,expected=m.groups()
        if int(index)!=j+1 or Path(name).name!=name:
            raise ValueError("ATTACHMENT_ORDER")
        if Path(name).suffix.lower() not in {".tsv",".csv",".txt",".md"}:
            continue
        end=markers[j+1].start()-2 if j+1<len(markers) else len(main)
        data=main[m.end()+2:end].encode()
        if digest(data)!=expected:
            raise ValueError("ATTACHMENT_DRIFT")
        yield Path(name),data


def learning(folder):
    import engineering_lessons
    if (folder/"learner.sha256").read_text().strip()!=digest(Path(engineering_lessons.__file__).read_bytes()):
        raise ValueError("LESSON_WORKER_DRIFT")
    return engineering_lessons


def capability_review(folder,joined):
    if not (folder/"selection.sha256").is_file():
        return
    try:
        import process_planning as choices
        if digest(Path(choices.__file__).read_bytes())!=(folder/"selection.sha256").read_text().strip():
            raise ValueError("SELECTION_WORKER_DRIFT")
        path=folder/"capabilities.tsv"
        body=choices.evaluate(folder)
        if body is None and not path.exists():
            print("SELECTION NO_PAIRED_LOGS CHECK_ACTUAL_SCOPE NO_TRANSFER")
            return
        index=folder/"verification/probes.tsv"
        if body is None or not index.is_file():
            raise ValueError("MISSING_PROBES")
        pin=folder/"probes.sha256"
        if joined:
            if path.read_text()!=body or pin.read_text().strip()!=digest(index.read_bytes()):
                raise ValueError("PROBE_DRIFT")
        else:
            put(path,body)
            put(pin,digest(index.read_bytes())+"\n")
        print("SELECTION",len(body.splitlines())-1,"CANDIDATES",path,"NO_TRANSFER")
    except (ImportError,OSError,ValueError,csv.Error,KeyError,TypeError) as exc:
        print("SELECTION_BLOCKED",str(exc)[:100],"NO_TRANSFER")


def process_review(folder,joined):
    if (folder/"learner.sha256").exists() and consult.info(folder)["mode"]=="auto":
        try:
            lessons=learning(folder)
            inputs=list(attachments((folder/"case/main.md").read_bytes().decode()))
            status=lessons.series(ROOT,folder,inputs,write=not joined)
            if status!="NOT_APPLICABLE":
                print("METHOD_REUSE",status,"NO_TRANSFER")
        except (ImportError,OSError,ValueError,KeyError,csv.Error,ArithmeticError) as exc:
            print("METHOD_BLOCKED",str(exc)[:120],"NO_TRANSFER")
    if not (folder/"process.sha256").exists():
        return
    try:
        import manufacturing_review as process
        if (folder/"process.sha256").read_text().strip()!=digest(Path(process.__file__).read_bytes()):
            raise ValueError("PROCESS_WORKER_DRIFT")
        data=process.prepare(attachments((folder/"case/main.md").read_bytes().decode()))
        if consult.info(folder)["mode"]=="auto":
            try:
                lessons=learning(folder)
                print("METHOD_REUSE",lessons.recall(ROOT,folder,data,write=not joined),"NO_TRANSFER")
            except (ImportError,OSError,ValueError,csv.Error) as exc:
                print("METHOD_BLOCKED",str(exc)[:120],"NO_TRANSFER")
        if not data:
            print("PROCESS_REVIEW NEED_ENVELOPES_OR_OTHER_METHOD NO_TRANSFER")
            return
        dest=folder/"process.tsv"
        if joined:
            if dest.read_text()!=data:
                raise ValueError("PROCESS_RESULT_DRIFT")
        else:
            put(dest,data)
        print("PROCESS_REVIEW SECTION_SCREEN",len(data.splitlines())-1,dest,"NO_TRANSFER")
    except (ImportError,OSError,UnicodeError,ValueError,csv.Error) as exc:
        print("PROCESS_BLOCKED",str(exc)[:108],"NO_TRANSFER")


def first_preflight(folder):
    """Rejected drafts may get an isolated diagnostic. Always propagate the original failure."""
    case = folder/"case"
    if case.is_symlink() or any((case/n).is_symlink() for n in (*DRAFTS[0], "main.md", *optional_files("first"))):
        raise ValueError("REDIRECTED_FIRST_INPUT")
    draft = case/"first.tsv"
    pin = digest(draft.read_bytes())
    try:
        execute(PREFLIGHT, "--source", case/"main.md", "--draft", draft, "--format", "first")
    except ValueError as exc:
        if (str(exc).startswith(PREFLIGHT+" exit 1 ") and (folder/"quantity.sha256").is_file()
                and (ROOT/DIAGNOSTIC).is_file() and (folder/"decision.sha256").is_file()):
            try:
                import quantity_diagnostic
                quantity_diagnostic.inspect(folder, attachments, pin, decisions)
            except (ValueError, OSError, UnicodeError, ImportError, csv.Error, ArithmeticError) as problem:
                print("PREFLIGHT_DIAGNOSTIC_BLOCKED", str(problem)[:120], "NO_TRANSFER")
        raise
    if digest(draft.read_bytes()) != pin:
        raise ValueError("FIRST_CHANGED_DURING_PREFLIGHT")


def advance(folder, join, override, *, records=None, workspace=None, out=None):
    check_case(folder)
    case = folder / "case"
    prior = None
    design = (folder/"design.sha256").is_file()
    if design:
        import design_questions as dq
    elif any((case/n).exists() for n in ("design.tsv","design-results.tsv","tolerance.tsv")):
        raise ValueError("DESIGN_WORKER_UNAVAILABLE")
    assumption_status = None
    lens = check_assumptions(folder)
    if lens:
        import assumption_audit as aa
        aa.check_return(case, consult.info(folder)["state"]=="REQUESTED" and
                        not user_stops((folder/"request.md").read_text(),"model"))
    extra = extra_ready(folder, override)
    for i, stage in enumerate(STAGES):
        receipt = folder / (stage + ".pin")
        report = folder / (stage + ".tsv")
        if receipt.exists():
            prior = receipt.read_text().strip()
            # Existing opinions are not requested again. The core projection is always rechecked.
            current = audit(folder, stage, prior, False)
            saved = "".join("\t".join(row.split("\t")[:6]) + "\n"
                            for row in report.read_text().splitlines())
            if current != saved:
                raise ValueError("AUDIT_DRIFT " + stage)
            verify_decisions(folder,stage)
            if design:
                dq.receipt(folder,stage,verify=True)
            quantities(folder,stage,verify=True)
            if lens:
                assumption_status = aa.receipt(folder,stage,verify=True)
            continue
        if join:
            raise ValueError("UNFINISHED " + stage)
        if stage!="update" and (case/"options.tsv").exists():
            raise ValueError("EARLY_LATER_FILES")
        if stage=="update" and (case/"options.tsv").exists():
            import review_cycle, review_packet
            review_cycle.table(case/"options.tsv",review_packet.OPTIONS)
        if (stage=="first" and any((case/n).exists() for n in ("readings.tsv","usage.tsv","assessment.tsv","design-results.tsv","standards.tsv","tolerance.tsv",*LATER_QUANTITY))) or any(
                (case / n).exists() for group in DRAFTS[i+1:] for n in group):
            raise ValueError("EARLY_LATER_FILES")
        required = DRAFTS[i] if extra or i else ("first.tsv",)
        if any(not (case / n).is_file() for n in required):
            raise ValueError("NEED " + " ".join(required))
        goals = None
        if (folder/"delivery.sha256").exists():
            import delivery_goals as dg
            goals = dg.stage(folder, ROOT, stage)
            dg.inspect(goals)
        if i == 0:
            first_preflight(folder)
        if extra and prior and not (case / "tasks.tsv").is_file():
            extra = False
        if any((case/name).is_symlink() for name in optional_files(stage)):
            raise ValueError("REDIRECTED_OPTIONAL_INPUT")
        if design:
            from datetime import date
            dq.report(folder,stage,date.today())
        projection=decisions(folder,stage)
        if lens:
            aa.compare(case,stage)  # Reject invalid dispositions before writing a seal.
        if extra:
            opts = ["--prior-sha256", prior] if prior else []
            pin = execute(SEAL, "--case", case, "--stage", stage, *opts).strip()
        else:
            pin = core_seal(case, stage)
        put(report, audit(folder, stage, pin, extra))
        if projection:
            path=folder/("decision-"+stage+".tsv")
            put(path,projection)
            print("DECISIONS",stage,",".join(r.split("\t")[9] for r in projection.splitlines()[1:]),path,"NO_TRANSFER")
        quantities(folder,stage)
        if lens:
            aa.receipt(folder,stage)
        if design:
            dq.receipt(folder,stage)
        put(receipt, pin + "\n")
        print("RECORDED", stage, pin, report)
        if stage == "first":
            if goals:
                dg.lookup(sys.modules[__name__], folder, goals)
            process_review(folder,False)
            research(folder,override,number=int(consult.info(folder)["round"]))
        if stage == "impact":
            capability_review(folder,False)
        if stage == "impact" and (folder/"learner.sha256").exists():
            try:
                print("LESSON_REVIEW",learning(folder).flag(folder),"PENDING")
            except (ImportError,OSError,ValueError,csv.Error,KeyError) as exc:
                print("LESSON_REVIEW_BLOCKED",str(exc)[:120],"NO_TRANSFER")
        if stage == "first" and BASIS in (folder / "route.tsv").read_text():
            print("BASIS_REVIEW", "LOCAL_CHECK_FIRST", "SEE_INSTRUCTIONS", "NO_TRANSFER")
        return 0
    if not join:
        raise ValueError("ALREADY_RECORDED")
    outcome = (preview_next(folder, records, workspace, out, verified=True)
               if out or records else collect_outcome(folder, verified=True))
    reopened = outcome["engineering"]["reopened"]
    review = _read_tsv(folder / "update.tsv")
    if BASIS in (folder / "route.tsv").read_text():
        note = re.search(r"(?ms)^#+ +判据依据[^\n]*\n(.*?)(?=^#+ |\Z)", (case / "later.md").read_text())
        status = "NOTE_FOR_REVIEW" if note and note[1].strip() else "PENDING_MISSING_BASIS"
        print("BASIS_REVIEW", status, "NO_TRANSFER")
    print("REOPEN", ",".join(reopened) or "-")
    print("AFTER_DECISIONS", ",".join(r["id"] for r in review if r["audit"] == "REOPEN") or "-")
    print("UNRESOLVED", ",".join(r["id"] for r in review if r["action"] == "open") or "-")
    print("ENGINEERING_STATUS", outcome["engineering"]["status"],
          "PENDING", len(outcome["pending"]))
    print("ENGINEERING_SCOPE 未决项与下一动作视图，不构成工程签审或产品放行 NO_TRANSFER")
    for row in outcome["pending"]:
        # The decision data lives in next-actions.tsv. These lines are a summary.
        print("NEXT_ACTION", row["_key"], row["issue"], row["_state"],
              row["_dispatch"], row["_flags"], row["action"][:80])
    if (folder/"decision.sha256").exists():
        print("DECISIONS_RECHECKED",folder/"decision-update.tsv","NO_TRANSFER")
    cfg = consult.info(folder)
    count = 0
    for path in folder.glob("opinion-*.md"):
        try:
            i = int(path.stem.split("-")[-1])
            receipt = consult.home(ROOT, cfg["key"]) / f"r{i}.reply"
            if receipt.read_text() == digest(path.read_bytes()):
                count += 1
            else:
                print("CONSULT_UNVERIFIED changed opinion", i)
        except (OSError, ValueError):
            print("CONSULT_UNVERIFIED missing receipt", path.name)
    print("CONSULT", cfg["state"], "OPINIONS", count,
          "NOT_CONSULTED" if not count else "REQUIRES_ADJUDICATION")
    process_review(folder,True)
    capability_review(folder,True)
    research(folder,override)
    try:
        lessons=learning(folder)
        lessons.flag(folder)
        print("LESSONS",lessons.capture(folder),"CANDIDATE_ONLY")
    except (ImportError,OSError,ValueError,csv.Error,KeyError) as exc:
        print("LESSON_CAPTURE_BLOCKED",str(exc)[:120],"NO_TRANSFER")
    if "工程复审范围" in (folder/"route.tsv").read_text():
        status = "SCOPE_ONLY" if (folder/"review-scope.tsv").is_file() else "BLOCKED_MISSING_SCOPE"
        print("ENGINEERING_REVIEW",status,"CHECK_ISSUE_HISTORY_AND_STANDARDS NO_TRANSFER")
    if not lens and (folder/"assumption-scope.tsv").is_file():
        with (folder/"assumption-scope.tsv").open() as sf:
            assumption_status=next(csv.DictReader(sf,delimiter="\t"))["role"]
        if assumption_status=="CORE_ONLY":
            print("ASSUMPTION_AUDIT BLOCKED CORE_ONLY NO_DECISION_REVIEW NO_TRANSFER")
    print("FORMAL_REVIEW_ONLY. Review physical coverage, evidence and decisions. Product HOLD.")
    if (folder/"functional-links.tsv").exists():
        import functional_links
        missing = functional_links.recheck(folder)
        if missing:
            print("FUNCTIONAL_RECHECK", ",".join(missing), "HOLD NO_TRANSFER")
            return 2
    if assumption_status in {"MISSING_VIEW","PENDING_DISPOSITION","MISSING_COMPONENT"}:
        print("ASSUMPTION_AUDIT BLOCKED",assumption_status,"DECISION_USE_ON_HOLD NO_TRANSFER")
        return 2
    return 0


CRITERIA = "next-action-v2"


def _read_tsv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", strict=True))


def _recorded_inputs(folder, recheck=True):
    """Replay immutable projections, including old releases, without running research."""
    import drawing_gate
    drawing_gate.recheck(folder)
    if (folder / "configuration.pin").exists():
        import config_graph
        config_graph.recheck(folder)
    if not (folder/"start.sha256").is_file() or (folder/"start.sha256").read_text() != manifest(folder):
        raise ValueError("INPUT_DRIFT")
    if (folder/"revision-links.tsv").exists():
        import revision_links
        revision_links.recheck(folder)
    if (folder/"functional-links.tsv").exists():
        import functional_links
        functional_links.recheck(folder)
    cfg = consult.info(folder)
    if not all(re.fullmatch("[a-f0-9]{64}", cfg[name]) for name in ("key", "version")):
        raise ValueError("BAD_DECISION_IDENTITY")
    if recheck:
        if (folder / "implementation.sha256").read_text() != implementation(CORE):
            print("IMPLEMENTATION_DRIFT", folder, "PLAN_FROM_RECORDED_OUTCOME NO_TRANSFER")
        for stage in STAGES:
            pin = folder / (stage + ".pin")
            if not pin.is_file() or pin.is_symlink():
                raise ValueError("UNFINISHED " + stage)
            report = (folder / (stage + ".tsv")).read_text()
            saved = "".join("\t".join(line.split("\t")[:6]) + "\n" for line in report.splitlines())
            if audit(folder, stage, pin.read_text().strip(), False) != saved:
                raise ValueError("AUDIT_DRIFT " + stage)
            verify_decisions(folder, stage)
    return cfg


def frozen_input_digests(folder):
    """Hashes for the user's request, main intake text and declared attachments."""
    request = (folder / "request.md").read_bytes()
    main = (folder / "case/main.md").read_bytes()
    values = {digest(request), digest(main)}
    text = main.decode("utf-8", errors="replace")
    values.update(re.findall(r"(?m)^附件 \d+　[^\n]+　SHA256 ([a-f0-9]{64})$", text))
    return values


def collect_outcome(folder, records=None, workspace=None, now=None, *, receipts=None, history=None, verified=False):
    """Use the same recorded observations, issue history and limits at join and resumption."""
    import next_action as na
    cfg = _recorded_inputs(folder, not verified)
    decision, version = cfg["key"], cfg["version"]
    journal = na.shared_history(ROOT, decision)
    if history is None:
        history, current = na.snapshots(journal, None)
        if receipts is None:
            receipts = current
    events = []
    review = _read_tsv(folder/"update.tsv")
    reopened = [r["id"] for r in _read_tsv(folder/"impact.tsv") if r["audit"] == "REOPEN"]
    after = [r["id"] for r in review if r["audit"] == "REOPEN"]
    unresolved = [r["id"] for r in review if r["action"] == "open"]
    reasons = {r["id"]: r["reason"] for r in _read_tsv(folder/"case/update.tsv")}
    task_file = folder/"case/tasks.tsv"
    tasks = {r["id"]: r for r in _read_tsv(task_file)} if task_file.is_file() else {}
    trials = {}
    if (folder/"decision.sha256").exists():
        for trial in _read_tsv(folder/"decision-update.tsv"):
            trials[trial["probe"]] = trial
    ledger, states = {}, {}
    if records:
        import review_cycle as rc
        ledger, states = rc.issue_states(records, workspace, now)
        sources = {r["id"]: r["sha256"] for r in _read_tsv(records/"sources.tsv")}
        events = _read_tsv(records/"events.tsv")
        for node, item in states.items():
            item["basis"] = na.review_basis(ledger[node], events, sources)
        # A task without an ER can also make a false completion claim. Keep it
        # visible on join/next as a non-dispatchable review, using the same gate.
        claims = rc.table(Path(records)/"tasks.tsv", rc.TASKS)
        if any(task["status"] == "通过" for task in claims.values()):
            import review_board as board
            checked = {}
            if workspace is not None and (Path(records)/"overview.tsv").is_file():
                report = board.assemble(Path(workspace), Path(records), Path(workspace)/"preview.html",
                                        now or datetime.now(timezone.utc))
                checked = {t["id"]: t for t in report["tasks"]}
            for code, task in claims.items():
                view = checked.get(code, {})
                if task["status"] != "通过" or view.get("status") == "通过":
                    continue
                key = "TASK-ORIGIN-" + code
                rc.require(key not in ledger, "ambiguous evidence review id")
                reason = view.get("blocker", "缺完整原卷，无法核实任务通过来源")
                ledger[key] = dict(id=key, level="P0", title=task["title"], owner=task["recipient"],
                                   accept=task["accept"], impact=code, cause=key,
                                   next="按原任务核验独立执行、复核和前置项", blocker=reason)
                states[key] = dict(state="BLOCKED", dispatch="NO", flags="UNVERIFIED_COMPLETION",
                                   resume_if=reason, node=code, event="-", owner=task["recipient"],
                                   action=ledger[key]["next"], basis=na.digest(repr(task)))
    functional_gaps = []
    if (folder/"functional-links.tsv").exists():
        import functional_links
        functional_gaps = functional_links.pending(folder,ledger,states)
    for node in unresolved:
        if node in ledger:
            # Never let a text collision erase an unadjudicated workflow observation.
            raise ValueError("AMBIGUOUS_ISSUE_ID " + node)
        reason, task = reasons[node], tasks.get(node,{})
        probes = [t for t in trials.values() if t["node"] == node]
        waiting = probes and all(t["next"].startswith(("HOLD_", "WAIT_", "STOP_")) for t in probes)
        reason_to_wait = ",".join(t["next"] for t in probes) if waiting else "-"
        work = task.get("observation") or reason
        tested = [t for t in probes if t["finding"] in {
            "CHALLENGE_PREMISE", "CHALLENGE_RIVAL", "BOTH_COMPATIBLE", "REOPEN_BOTH"}]
        fresh = [t for t in probes if t["finding"] == "PENDING" and t["access"] == "ready"
                 and t["power"] in {"DISJOINT", "OVERLAP"} and t["order"] != "STOP"]
        review_wait = bool(tested) and not fresh
        parents = next(r["needs"] for r in review if r["id"] == node).split(",")
        dependency_wait = [p for p in parents if p in unresolved and
                           states.get(p, {}).get("state") == "WAIT_EVIDENCE"] if not fresh else []
        if review_wait:
            work = "复核已测反例及处置：" + "；".join(dict.fromkeys(t["purpose"] for t in tested))
            reason_to_wait = "TESTED_PROBE_NEEDS_DISPOSITION"
        elif dependency_wait:
            waiting = True
            reason_to_wait = "PREREQUISITE_WAIT_EVIDENCE"
            work = "等待前置缺证：" + ",".join(dependency_wait) + "；" + reason
        ledger[node] = {"id": node, "title": reason, "level": task.get("priority", "-"),
                        "owner": "-", "cause": node, "impact": node, "blocker": reason,
                        "next": work, "accept": task.get("decision") or reason}
        # This stub has no separately registered acceptance criterion. Its
        # accept text is borrowed from the task question or the update reason,
        # so the action is released for evidence gathering and marked as
        # provisional. The review path marks the same gap MISSING_ACCEPT and
        # holds the dispatch. Both marks stay visible in the tables.
        stub_flags = ",".join(part for part in (reason_to_wait, "MISSING_ACCEPT_PROVISIONAL")
                              if part and part != "-")
        states[node] = {"state": "WAIT_REVIEW" if review_wait else "WAIT_EVIDENCE" if waiting else "OPEN",
                        "action": work, "expected": task.get("expected", "-"),
                        "falsifier": task.get("opposite", "-"), "owner": "-",
                        "node": node, "event": "-", "resume_if": reason,
                        "depends": ",".join(dependency_wait) or "-",
                        "flags": stub_flags, "dispatch": "NO" if review_wait or waiting else "YES",
                        "basis": na.digest(repr((task,reason,probes)))}
    try:
        import consult_budget
        limits = consult_budget.limits(ROOT, decision)
    except (ImportError, OSError, ValueError, csv.Error):
        limits = {"budget_key":decision, "state":"UNKNOWN", "rounds_left":0, "lookups_left":0}
    outcome = {"decision":decision, "input_sha":version, "criteria":CRITERIA,
               "process":{"complete":True, "stages":list(STAGES), "pending":""},
               "engineering":{"status":"无未决项", "reopened":reopened, "after":after,
                              "unresolved":unresolved, "formal_review_only":True},
               "issues":states, "ledger":ledger, "limits":limits}
    if (folder/"delivery.sha256").exists():
        import delivery_goals as dg
        if (folder/"delivery.sha256").read_text() == implementation(dg.ASSETS):
            if dg.inspect(dg.stage(folder, ROOT, "update")):
                outcome["engineering"]["status"] = "交付待补证"
        else:
            print("DELIVERY_GOALS FROZEN_POLICY_ONLY HOLD NO_TRANSFER")
            outcome["engineering"]["status"] = "旧卷待版本核查"
    outcome["pending"] = na.plan_next(outcome, ledger, trials, receipts, limits)
    import failure_review
    failure_review.apply(ROOT, folder, journal, outcome["pending"], history, events)
    if (folder/"packet.sha256").is_file():
        import review_packet, design_questions
        # A historical next preview replays old decisions only. It cannot
        # silently upgrade them to a new review policy or spend a new lookup.
        if (folder/"packet.sha256").read_text()!=implementation(PACKET) or (
                folder/"implementation.sha256").read_text()!=implementation(CORE):
            outcome["engineering"]["status"]="旧卷待版本核查"
            print("REVIEW_PACKET FROZEN_POLICY_ONLY NO_TRANSFER")
            return outcome
        check_case(folder)
        design_questions.receipt(folder,"update",verify=True)
        lens=None
        if (folder/"case/assumptions.sha256").exists():
            import assumption_audit
            lens=assumption_audit.receipt(folder,"update",verify=True)
        elif (folder/"assumption-scope.tsv").exists():
            lens="MISSING_COMPONENT"
        gaps=[]
        if cfg["mode"]!="off":
            gaps=review_packet.research_gaps(folder,cfg,ROOT)
        gaps.extend(functional_gaps)
        packet=review_packet.decision_rows(folder,outcome["pending"],lens,source_gaps=gaps)
        outcome["review_packet"]=packet
        print("REVIEW_PACKET",packet[0]["route"],packet[0]["reason"],"NO_TRANSFER")
        if packet[0]["route"]!="REVIEW_CANDIDATE":
            outcome["engineering"]["status"]="研究未完"
    if outcome["pending"] or reopened or after or unresolved:
        outcome["engineering"]["status"] = "未通过"
    return outcome


def _save_view(work, outcome, history, receipts):
    import next_action as na
    import failure_review
    failure_review.export(work, outcome["pending"])
    if "review_packet" in outcome:
        import review_packet
        na.publish(work/"review-packet.tsv",review_packet.render(outcome["review_packet"]))
    elif (work/"review-packet.tsv").exists():
        raise ValueError("OLD_PACKET_USE_NEW_OUTPUT")
    na.write_actions(work/"next-actions.tsv", outcome["pending"])
    body = "key\tissue\tstate\tdispatch\tflags\towner\n"
    for row in outcome["pending"]:
        body += "\t".join([row["_key"], row["issue"], row["_state"], row["_dispatch"],
                           row["_flags"], row["owner"]]) + "\n"
    na.publish(work/"next-actions-state.tsv", body)
    na.publish(work/"next-action.sha256", digest(Path(na.__file__).read_bytes())+"\n")
    na.write_views(work, history, receipts)


def preview_next(folder, records=None, workspace=None, out=None, *, verified=False):
    import next_action as na
    cfg = _recorded_inputs(folder, False)
    work = na.workdir(out or Path(str(folder) + "-next"), folder, records)
    journal = na.shared_history(ROOT, cfg["key"])
    # A read-only preview must never create an authority or consume a round.
    history, receipts = na.snapshots(journal, work)
    result = collect_outcome(folder, records, workspace, receipts=receipts, history=history, verified=verified)
    if journal.exists():
        with na.exclusive(journal):
            latest, receipts = na.snapshots(journal, work)
            if latest != history:
                raise ValueError("RECEIPTS_CHANGED_RETRY_PREVIEW")
            _save_view(work, result, latest, receipts)
    else:
        _save_view(work, result, history, receipts)
    return result


def _handoff(entry, row):
    label = row["key"] + "#" + row["attempt"]
    return (f"{label}\n负责人 {row['owner']}\n输入摘要 {row['input_sha']}\n"
            f"原问题 {entry['issue']}　事件 {entry['source_event']}　决策 {entry['decision']}\n"
            f"范围 {entry['scope']}　依赖 {entry['depends']}\n"
            f"本次说明 {row['reason']}\n当前任务 {entry['action']}\n需要检查 {entry['expected']}\n"
            f"反向预期或未决条件 {entry['falsifier']}\n复查依据 {entry['accept_ref']}\n"
            "按原权限执行，先交还独立的接收回执，含上方独立一行的动作号和尝试号。"
            "另存新产物与原反例、无关对照、最小缺证。未获授权不得求解、改判据、签审或放行。\n")


def record_receipt(folder, work, args):
    """Only the active Codex task dispatches. Verify each transition under the decision lock."""
    import next_action as na
    import failure_review as fr
    work = na.workdir(work, folder, args.records)
    cfg = _recorded_inputs(folder, False)
    journal = na.shared_history(ROOT, cfg["key"])
    with na.exclusive(journal):
        history, receipts = na.snapshots(journal, work)
        old = receipts.get(args.key)
        now = datetime.now(timezone.utc).isoformat()
        def refresh():
            return collect_outcome(folder, args.records, args.workspace, receipts=receipts,
                                   history=history, verified=True)

        def lookup(plan):
            return next((x for x in plan["pending"] if x["_key"] == args.key), None)

        def consult_pending(plan):
            item = lookup(plan)
            if item and item["_state"] == "SIDE_REQUIRED":
                fr.consult_once(ROOT, folder, journal, item, history)
                plan = refresh()
                item = lookup(plan)
            _save_view(work, plan, history, receipts)
            if item and "_side" in item:
                s = item["_side"]
                print("FAILURE_REVIEW", s["state"], s["ticket"], s["sha"], s["detail"], "NO_TRANSFER")
            return plan

        outcome = collect_outcome(folder, args.records, args.workspace, receipts=receipts, history=history)
        version = outcome["input_sha"]
        if version != cfg["version"] or outcome["decision"] != cfg["key"] or args.input_sha not in ("-",version):
            raise ValueError("INPUT_VERSION_MISMATCH")
        entry = lookup(outcome)
        if old and old["owner"] != args.owner:
            raise ValueError("RESOURCE_CLAIMED " + args.key)
        if old and old["input_sha"] != version:
            raise ValueError("STALE_RECEIPT " + args.key)
        if old and (args.attempt is not None or int(old["attempt"]) > 1) and args.attempt != int(old["attempt"]):
            raise ValueError("WRONG_ATTEMPT " + args.key)
        if args.state in ("claim", "reopen", "diagnose", "adjudicate"):
            if not entry or entry["owner"] not in ("-", args.owner):
                raise ValueError("ACTION_NOT_IN_PLAN_OR_WRONG_OWNER")
            if args.state == "adjudicate":
                fr.adjudicate(journal, entry, args, now)
                decided = refresh()
                # Keep the lead decision visible even when a challenge issues a new ticket.
                na.publish(work/(args.ticket+"-decision.tsv"),
                           (journal.parent/"failure-review"/args.ticket/"decision.tsv").read_text())
                consult_pending(decided)
                return 0
            if args.state == "diagnose" or entry["_state"] == "SIDE_REQUIRED":
                if "_side" not in entry:
                    raise ValueError("DIAGNOSIS_NOT_DUE")
                consult_pending(outcome)
                if args.state == "diagnose":
                    return 0
                raise ValueError("DIAGNOSIS_BEFORE_RETRY")
        if args.state not in ("fail","request-revision"):
            if entry is None:
                raise ValueError("ACTION_NOT_IN_PLAN " + args.key)
            if not entry["_eligible"]:
                raise ValueError("NOT_DISPATCHABLE " + args.key + " " + entry["_state"])
            if entry["owner"] not in ("-", args.owner):
                raise ValueError("WRONG_OWNER " + args.key)
        if args.state == "request-revision":
            if entry is None:
                raise ValueError("ACTION_NOT_IN_PLAN " + args.key)
            receipts, row, mode = na.correction(receipts,args.key,args.owner,args.reviewer,
                                                 args.review_report,args.reason,now)
        elif args.state == "claim":
            if old and old["state"] in ("FAILED","ABANDONED","REVISION_REQUIRED"):
                raise ValueError("REOPEN_REQUIRED")
            receipts, row, mode = na.claim(receipts, args.key, args.owner, now, version)
        elif args.state == "reopen":
            if not (args.reason or "").strip() or args.reason.strip()=="-":
                raise ValueError("NO_REASON")
            note = args.reason
            if old and old["state"] == "REVISION_REQUIRED":
                note += "。复查依据 " + old["reason"]
            receipts, row, mode = na.reopen(receipts, args.key, args.owner, now, note)
        elif args.state == "dispatch":
            if entry["_dispatch"] != "YES" or not old:
                raise ValueError("NOT_DISPATCHABLE " + args.key)
            sent, ack = na.evidence_refs(args.dispatch, args.receipt, args.key, old["attempt"])
            receipts, row, mode = na.dispatch(receipts, args.key, args.owner, sent, ack, version, now)
        elif args.state == "return":
            if not old or old["state"] != "DISPATCHED":
                raise ValueError("NOT_RETURNABLE " + args.key)
            na.check_refs(old)
            if args.artifact and Path(args.artifact).is_file():
                proof = na.file_digest(args.artifact)
                if proof in frozen_input_digests(folder):
                    raise ValueError("INPUT_AS_ARTIFACT")
                if proof in {old["dispatch"].rsplit("#",1)[1],old["receipt"].rsplit("#",1)[1]}:
                    raise ValueError("RECEIPT_NOT_ARTIFACT")
                if not (args.measure or "").strip() or args.measure.strip()=="-":
                    raise ValueError("MISSING_MEASUREMENT")
                if any((r["artifact_sha"] == proof or r["artifact"] == str(Path(args.artifact).resolve()))
                       and (r["key"],r["attempt"]) != (args.key,old["attempt"])
                       and set(na.key_issues(r["key"])).intersection(na.key_issues(args.key))
                       for r in history):
                    raise ValueError("REUSED_ARTIFACT_REQUIRES_REVIEW")
            receipts, row, mode = na.returned(receipts, args.key, args.owner, args.artifact,
                                               args.measure, args.exit_code, now)
        else:
            receipts, row, mode = na.failed(receipts, args.key, args.owner, args.reason, now)
        if mode != "RESUME":
            history.append(row)
            na.publish(journal, na._body(history))
        updated = refresh()
        if args.state in ("fail", "request-revision"):
            consult_pending(updated)
        else:
            _save_view(work, updated, history, receipts)
        if row["state"]=="CLAIMED":
            path = work / (args.key + "-attempt-" + row["attempt"] + ".md")
            na.publish(path, _handoff(entry,row))
            print("HANDOFF_DRAFT", path, "NOT_SENT")
    print("RECEIPT", mode, row["key"], "ATTEMPT", row["attempt"], row["owner"], row["state"])
    return 0


def lesson_plan(records, workspace, work):
    """Failures of the review chain become lesson candidates. Rebuildable view.

    A candidate is not a requirement and not a shared method. The three
    controls (prior regression, an unseen product, an unrelated control) are
    read from an optional registration table; without them the candidate stays
    pending. Whether a candidate may be shared is a human decision.
    """
    import next_action
    import engineering_lessons as el
    rows, problems = el.harvest_from_records(records, workspace)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    body = "\t".join(el.COLUMNS) + "\n"
    for row in rows:
        body += "\t".join(str(row.get(name, "-")).replace("\t", " ").replace("\n", " ")
                           for name in el.COLUMNS) + "\n"
    next_action.publish(work / "lesson-candidates.tsv", body)
    examples = {}
    table = Path(records) / "lesson-examples.tsv"
    if table.is_file():
        for row in el.read(table):
            examples.setdefault(row.get("fingerprint", "-"), []).append(row)
    share = [el.shareability(row, examples.get(row["fingerprint"], []), workspace=workspace) for row in rows]
    gates = ("candidate", "fingerprint", "state", "prior_regression", "unseen_product",
             "unrelated_control", "effect_check", "problems", "decision")
    body = "\t".join(gates) + "\n"
    for item in share:
        body += "\t".join([item["candidate"], item["fingerprint"], item["state"],
                             item["gates"]["prior_regression"], item["gates"]["unseen_product"],
                             item["gates"]["unrelated_control"], item["gates"]["effect_check"],
                             item["problems"], item["decision"]]) + "\n"
    next_action.publish(work / "lesson-shareability.tsv", body)
    return rows, problems, share


def archive_plan(records, workspace, archive, work):
    """Index the ledger so a problem number reaches its own trail."""
    import next_action
    import archive_index
    rows, problems = archive_index.build(records, workspace, archive)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    next_action.publish(work / "archive-index.tsv", archive_index.render(rows))
    return rows, problems


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    trial = sub.add_parser("simulation-check", help="Screen one frozen design or physical evidence branch, never release")
    trial.add_argument("folder", type=Path)
    trial.add_argument("--root", type=Path, required=True)
    trial.add_argument("--revision", required=True)
    trial.add_argument("--branch", required=True)
    trial.add_argument("--purpose", choices=("design", "physical"), required=True)
    dual = sub.add_parser("simulation-status", help="Read-only dual design/physical scope view; never release")
    dual.add_argument("folder", type=Path)
    dual.add_argument("--root", type=Path, required=True)
    dual.add_argument("--revision", required=True)
    dual.add_argument("--branch", required=True)
    dgcheck = sub.add_parser("drawing-check", help="Check two reviews before process planning or CAM")
    dgcheck.add_argument("folder", type=Path)
    dgcheck.add_argument("--revision", required=True)
    if Path(__file__).with_name("execution_evidence.py").is_file():
        import execution_evidence
        execution_evidence.arguments(sub)
    function = sub.add_parser("functional-check", help="Verify sequence and functional review evidence for a change")
    function.add_argument("folder", type=Path)
    function.add_argument("--revision", required=True)
    function.add_argument("--root", type=Path, help="Controlled CAD root for detached revision tables")
    cg = sub.add_parser("config-check", help="Check pinned configuration data and trace invalidated consumers.")
    cg.add_argument("folder", type=Path)
    cg.add_argument("--revision", required=True)
    cg.add_argument("--root", type=Path)
    cg.add_argument("--previous", type=Path, help="Earlier configuration-graph.json")
    cg.add_argument("--changed", action="append", default=[], help="Additional source ID for impact analysis")
    cg.add_argument("--out", type=Path, help="Write diagnostics to a new directory, including on HOLD")
    links = sub.add_parser("revision-check", help="Verify resolved references before a model, drawing or derived result is reused.")
    links.add_argument("folder", type=Path)
    links.add_argument("--configuration", type=Path, help="Detached graph bound to this revision register")
    links.add_argument("--configuration-root", type=Path, help="Evidence root for a detached graph")
    links.add_argument("--revision", required=True)
    links.add_argument("--root", type=Path, help="Controlled source root for a detached historical audit")
    fits = sub.add_parser("fit-check", help="Check finished-size limits against independent linear requirements.")
    fits.add_argument("features", type=Path)
    fits.add_argument("--plan", type=Path, required=True)
    fits.add_argument("--revision", required=True)
    goals = sub.add_parser("delivery-goals", help="Check research targets, not actual delivery or approval.")
    goals.add_argument("file", type=Path)
    goals.add_argument("--baseline", type=Path, help="Retained previous goals. Changes require targeted review.")
    plan = sub.add_parser("delivery-plan", help="Derive an ordered work list from an independent template inventory. No execution.")
    for name in ("goals", "items", "sources", "fields", "work", "out"):
        plan.add_argument(name, type=Path)
    bundle = sub.add_parser("delivery-bundle", help="Check actual files against retained requirements. No release.")
    bundle.add_argument("goals", type=Path)
    bundle.add_argument("requirements", type=Path)
    bundle.add_argument("folder", type=Path)
    scope = sub.add_parser("delivery-scope", help="Check a review pack against the original BOM, process and model bindings. No production release.")
    scope.add_argument("folder", type=Path)
    scope.add_argument("--plan", required=True, type=Path)
    scope.add_argument("--revision", required=True)
    review = sub.add_parser("review", help="Read linked evidence and replay dispositions after the WF join")
    review.add_argument("records", type=Path)
    review.add_argument("--workspace", type=Path, required=True)
    review.add_argument("--output", type=Path, required=True)
    review.add_argument("--work", type=Path, help="Directory of the next-action and receipt views")
    checks = sub.add_parser("standards", help="Check the registered editions at citation or handoff")
    checks.add_argument("folder", type=Path)
    checks.add_argument("--stage", required=True, choices=("cite", "handoff"))
    nxt = sub.add_parser("next", help="Preview the next action for every open item")
    nxt.add_argument("folder", type=Path)
    nxt.add_argument("--records", type=Path, help="Review ledger folder with issues.tsv and events.tsv")
    nxt.add_argument("--workspace", type=Path, help="Root that holds the referenced evidence")
    nxt.add_argument("--out", type=Path, help="Work directory for the view and the ledger")
    clm = sub.add_parser("claim", help="Record the dispatch ledger of one next action")
    clm.add_argument("folder", type=Path)
    clm.add_argument("--key", required=True)
    clm.add_argument("--owner", required=True)
    clm.add_argument("--state", required=True,
                     choices=("claim", "dispatch", "return", "fail", "reopen", "request-revision", "diagnose", "adjudicate"))
    clm.add_argument("--local-evidence", type=Path, help="Only after user disables model calls")
    clm.add_argument("--ticket", help="Failure diagnostic identity")
    clm.add_argument("--opinion-sha", help="Exact reply reviewed by the lead")
    clm.add_argument("--disposition", choices=("change", "challenge", "stop"))
    clm.add_argument("--method", help="Different proposed method or resumption check")
    clm.add_argument("--counterexample", help="Observation that would refute this choice")
    clm.add_argument("--reviewer", help="Independent technical checker of the handoff, not ER approval")
    clm.add_argument("--review-report", type=Path, help="Evidence citing key#attempt and returned SHA256")
    clm.add_argument("--attempt", type=int, help="Current attempt, required on every retry")
    clm.add_argument("--dispatch", help="Saved outgoing handoff with KEY#ATTEMPT")
    clm.add_argument("--receipt", help="Saved receiving acknowledgment with KEY#ATTEMPT")
    clm.add_argument("--artifact", help="File returned by the action")
    clm.add_argument("--measure", help="What the artefact shows")
    clm.add_argument("--exit-code", default="-")
    clm.add_argument("--input-sha", default="-")
    clm.add_argument("--reason")
    clm.add_argument("--records", type=Path, help="Review ledger folder used to rebuild the plan")
    clm.add_argument("--workspace", type=Path, help="Root that holds the referenced evidence")
    clm.add_argument("--out", type=Path, help="Work directory that holds the ledger")
    rev = sub.add_parser("revision-plan", help="Turn the recorded case into the revision input")
    rev.add_argument("folder", type=Path)
    rev.add_argument("--records", type=Path, help="Review ledger that maps nodes to issues")
    rev.add_argument("--stage", default="impact")
    rev.add_argument("--out", type=Path, required=True)
    les = sub.add_parser("lessons", help="Harvest failure candidates from a review ledger")
    les.add_argument("records", type=Path)
    les.add_argument("--workspace", type=Path, required=True)
    les.add_argument("--out", type=Path, required=True)
    cst = sub.add_parser("consult-status", help="Read the quota and receipt states of one decision")
    cst.add_argument("folder", type=Path)
    cst.add_argument("--out", type=Path, help="Work directory for the ledger view")
    arc = sub.add_parser("archive-index", help="Index a review ledger into an archive trail")
    arc.add_argument("records", type=Path)
    arc.add_argument("--workspace", type=Path, required=True)
    arc.add_argument("--archive", type=Path, help="Archive directory that holds the message index")
    arc.add_argument("--out", type=Path, required=True)
    for label in ("start", "record", "join", "more", "lookup", "reply", "check-links"):
        cmd = sub.add_parser(label)
        cmd.add_argument("folder", type=Path)
        cmd.add_argument("--consult", choices=("auto", "off"))
        if label == "start":
            cmd.add_argument("request", type=Path)
            cmd.add_argument("--goals", type=Path, help="Freeze an existing delivery plan at intake")
            cmd.add_argument("--configuration-root", type=Path, help="Explicit evidence root for a detached graph")
            cmd.add_argument("--drawing-review", type=Path)
            cmd.add_argument("--drawing-revision")
            cmd.add_argument("inputs", nargs="*", type=Path)
            decision = cmd.add_mutually_exclusive_group()
            decision.add_argument("--decision", help="Stable product and decision ID across revisions")
            decision.add_argument("--continue-from", type=Path, help="Earlier registered WF folder with same decision")
            cmd.add_argument("--why", default="", help="Material change that requires revisiting this decision")
        elif label == "join":
            cmd.add_argument("--records", type=Path)
            cmd.add_argument("--workspace", type=Path)
            cmd.add_argument("--out",type=Path)
        elif label == "more":
            choose = cmd.add_mutually_exclusive_group(required=True)
            choose.add_argument("--evidence", type=Path)
            choose.add_argument("--issue")
            cmd.add_argument("--why", required=True)
        elif label in ("lookup", "reply"):
            cmd.add_argument("--round", type=int, required=True)
            if label == "lookup":
                cmd.add_argument("query")
            else:
                cmd.add_argument("opinion", type=Path)
                cmd.add_argument("--author", required=True)
    a = p.parse_args()
    try:
        if a.command == "simulation-check":
            import simulation_scope
            _recorded_inputs(a.folder, False)
            if (a.folder / "implementation.sha256").read_text() != implementation(CORE):
                raise ValueError("IMPLEMENTATION_DRIFT")
            return simulation_scope.evaluate(a.folder, a.root, a.branch, a.revision, a.purpose)
        if a.command == "simulation-status":
            import simulation_scope
            _recorded_inputs(a.folder, False)
            if (a.folder / "implementation.sha256").read_text() != implementation(CORE):
                raise ValueError("IMPLEMENTATION_DRIFT")
            return simulation_scope.dual(a.folder, a.root, a.branch, a.revision)
        if a.command == "drawing-check":
            import drawing_gate
            print("DRAWING_REVIEW", drawing_gate.inspect(a.folder, a.revision), "NO_TRANSFER")
            return 0
        if a.command in ("lessons", "archive-index", "consult-status", "revision-plan") and a.out:
            import next_action
            a.out = next_action.workdir(a.out, getattr(a,"folder",None), getattr(a,"records",None),
                                        getattr(a,"archive",None))
        if a.command == "delivery-plan":
            import delivery_plan
            return delivery_plan.compile_plan(ROOT, a.goals, a.items, a.sources, a.fields, a.work, a.out)
        if a.command == "delivery-bundle":
            # Never load Python from the candidate bundle.
            checker = Path.home()/".codex/skills/engineering-delivery/scripts/check-bundle.py"
            if not checker.is_file() or checker.resolve().is_relative_to(a.folder.resolve()):
                print("BLOCKED MISSING_TRUSTED_DELIVERY_SKILL", file=sys.stderr)
                return 1
            return subprocess.run([sys.executable, "-IB", checker, a.goals,
                                   a.requirements, a.folder], timeout=120).returncode
        if a.command == "delivery-goals":
            import delivery_goals as dg
            rows = dg.load(a.file, ROOT)
            old = dg.load(a.baseline, ROOT) if a.baseline else None
            dg.inspect(rows, old)
            return 2 if old is not None and old != rows else 0
        if a.command == "functional-check":
            import functional_links
            return functional_links.check(a.folder,a.revision,root=a.root)
        if a.command == "config-check":
            import config_graph
            config_graph.audit(a.folder, a.revision, root=a.root, previous=a.previous,
                               changed=a.changed, out=a.out)
            return 0
        if a.command == "revision-check":
            import config_graph
            config_graph.check_revision(a.folder, a.revision, configuration=a.configuration,
                                        evidence_root=a.configuration_root, root=a.root)
            import revision_links
            rev, edges, n, _ = revision_links.audit(a.folder, a.revision, root=a.root)
            print("REFERENCE_CHECK", rev, edges, n, "HOLD NO_TRANSFER")
            if any((a.folder/name).exists() for name in ("functional-plan.tsv","functional-drawings.tsv","functional-reviews.tsv")):
                import functional_links
                return functional_links.check(a.folder,rev,root=a.root)
            print("REFERENCES_ONLY FUNCTIONAL_SCOPE_UNVERIFIED NO_TRANSFER")
            return 0
        if a.command == "fit-check":
            import delivery_scope
            return delivery_scope.check_fits(a.plan, a.features, a.revision)
        if a.command == "delivery-scope":
            import delivery_scope
            return delivery_scope.audit(a.folder, a.plan, a.revision)
        if a.command == "evidence":
            return execution_evidence.command(a)
        if a.command == "review":
            try:
                import review_board
            except ImportError as exc:
                raise ValueError("REVIEW_BOARD_UNAVAILABLE") from exc
            return review_board.refresh(a)
        if a.command == "standards":
            try:
                import engineering_review
            except ImportError as exc:
                raise ValueError("ENGINEERING_REVIEW_UNAVAILABLE") from exc
            return engineering_review.inspect(a.folder, a.stage)
        if a.command == "start":
            return intake(a.folder, a.request, a.inputs, a.consult, a.decision, a.why, a.continue_from, a.goals,
                          a.drawing_review, a.drawing_revision, a.configuration_root)
        if a.command == "next":
            work = a.out or Path(str(a.folder) + "-next")
            outcome = preview_next(a.folder, a.records, a.workspace, work)
            print("ENGINEERING_STATUS", outcome["engineering"]["status"])
            print("ENGINEERING_SCOPE 未决项与下一动作视图，不构成工程签审或产品放行 NO_TRANSFER")
            print("PENDING", len(outcome["pending"]))
            for row in outcome["pending"]:
                print("NEXT_ACTION", row["_key"], row["issue"], row["_state"],
                      row["_dispatch"], row["_flags"], row["action"][:80])
            print("NEXT_ACTIONS", work / "next-actions.tsv")
            return 0
        if a.command == "claim":
            work = a.out or Path(str(a.folder) + "-next")
            return record_receipt(a.folder, work, a)
        if a.command == "revision-plan":
            import decision_review
            if a.stage not in STAGES or not (a.folder/(a.stage+".pin")).is_file():
                raise ValueError("MISSING_STAGE_PIN " + a.stage)
            _recorded_inputs(a.folder,False)
            rows = decision_review.revision_inputs(a.folder, a.stage, records=a.records)
            work = Path(a.out)
            work.mkdir(parents=True, exist_ok=True)
            next_action.publish(work / "revision-inputs.tsv", decision_review.revision_table(rows))
            body, proposed = decision_review.proposed_events(rows)
            next_action.publish(work / "proposed-events.tsv", body)
            changed = sum(1 for row in rows if row["change"] == "YES")
            print("REVISION_INPUTS", len(rows), "CHANGE", changed,
                  "PROPOSED_EVENTS", len(proposed), "NO_TRANSFER")
            print("REVISION_INPUTS", work / "revision-inputs.tsv")
            print("PROPOSED_EVENTS", work / "proposed-events.tsv")
            return 0
        if a.command == "lessons":
            rows, problems, share = lesson_plan(a.records, a.workspace, a.out)
            print("LESSON_CANDIDATES", len(rows),
                  "READY_FOR_HUMAN_DECISION",
                  sum(1 for item in share if item["state"] == "READY_FOR_HUMAN_DECISION"),
                  "NO_TRANSFER")
            for problem in problems:
                print("CHECK", problem)
            print("LESSON_CANDIDATES", a.out / "lesson-candidates.tsv")
            print("LESSON_SHAREABILITY", a.out / "lesson-shareability.tsv")
            return 2 if problems else 0
        if a.command == "consult-status":
            import consult_budget
            cfg = consult.info(a.folder)
            budget = consult_budget.limits(ROOT, cfg["key"])
            try:
                rows = consult_budget.read(consult_budget.resolve(ROOT, cfg["key"]))
            except ValueError:
                rows = []
            print("CONSULT_STATE", cfg["state"], "ROUND", cfg["round"], "KEY", cfg["key"])
            print("BUDGET_KEY", budget["budget_key"], "ROUNDS_LEFT", budget["rounds_left"],
                  "LOOKUPS_LEFT", budget["lookups_left"], "STATE", budget["state"], "NO_TRANSFER")
            counts = {}
            for row in rows:
                counts[row.get("state", "-")] = counts.get(row.get("state", "-"), 0) + 1
            for state in consult_budget.RECEIPT_STATES:
                print("RECEIPT_STATE", state, counts.get(state, 0))
            for row in rows:
                print("RECEIPT_ROUND", row.get("round", "-"), row.get("state", "-"),
                      row.get("decision_impact", "-"), row.get("reason", "-"))
            if a.out:
                work = Path(a.out)
                work.mkdir(parents=True, exist_ok=True)
                body = "\t".join(consult_budget.FIELDS) + "\n"
                for row in rows:
                    body += "\t".join(str(row.get(field, "-")).replace("\t", " ").replace("\n", " ")
                                       for field in consult_budget.FIELDS) + "\n"
                next_action.publish(work / "consult-budget.tsv", body)
                print("CONSULT_BUDGET", work / "consult-budget.tsv")
            return 0
        if a.command == "archive-index":
            rows, problems = archive_plan(a.records, a.workspace, a.archive, a.out)
            print("ARCHIVE_INDEX", len(rows), "NO_TRANSFER")
            for problem in problems:
                print("CHECK", problem)
            print("ARCHIVE_INDEX", a.out / "archive-index.tsv")
            return 2 if problems else 0
        fixed=consult.info(a.folder)["mode"]
        if fixed!="off" and (a.consult=="off" or os.getenv("WF_CONSULT")=="off"):
            print("UNAUTHORIZED_OFF_IGNORED original order is automatic")
        a.consult=fixed
        if a.command in ("record", "join"):
            return advance(a.folder, a.command == "join", a.consult, records=getattr(a,"records",None),
                           workspace=getattr(a,"workspace",None), out=getattr(a,"out",None))
        check_case(a.folder)
        if a.command=="check-links":
            from research_actions import draft_links
            links=draft_links(a.folder)
            for node,tags,status in links:
                print("DRAFT",node,tags,status)
            print("DRAFT_ONLY" if links else "NO_LOCAL_CITATIONS","NO_TRANSFER")
            return 2 if any(status=="MISSING_OR_DUPLICATE" for _,_,status in links) else 0
        if a.command == "reply" and user_stops((a.folder/"request.md").read_text(),"model"):
            print("USER_DISABLED MODEL NOT_CONSULTED")
            return 2
        if not extra_ready(a.folder, a.consult):
            print("NOT_CONSULTED")
            return 2
        evidence = None

        def check_evidence(raw):
            nonlocal evidence
            reason = evidence_preflight(a.folder, raw)
            if reason:
                raise ValueError("LOCAL_REVIEW_ONLY " + reason +
                                 " NO_NEW_ROUND NO_TRANSFER. Review the source locally. "
                                 "Use --issue only for an unresolved, decision-changing question.")
            evidence = raw

        state = consult.operation(ROOT, a.folder, a, check_evidence=check_evidence)
        print(state)
        if a.command=="more" and state.startswith("REQUESTED "):
            research(a.folder,a.consult,number=int(state.split()[1]),evidence=evidence)
        return 0 if state.startswith(("REQUESTED", "OPINION_RECORDED", "LOOKUP_RESERVED")) else 2
    except (OSError, UnicodeError, ValueError, csv.Error, StopIteration, KeyError, ImportError) as exc:
        print("BLOCKED", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
