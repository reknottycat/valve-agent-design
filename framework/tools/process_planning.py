"""Tool sourcing and capability checks for manufacturing review. No CAM execution."""
from pathlib import Path
import csv
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import re

from research_trace import require
from drawing_gate import CAM

TIERS = ("open", "maker", "commercial")
# Reuse two measured rows in a native output table. One mapping per claimed capability.
MAP = ("software build tier operation capability scope access log sha256 "
       "case_key value_key hit clear").split()
CUTTING = (r"工艺卡|切槽|倒扣加工|机加工|镗|铣|钻|铰|车削|车床|加工中心|切削|刀具|选刀|刀杆|刀柄|夹持|毛坯|加工工序|加工方案|"
           r"内孔加工|外圆加工|磨削|拉削|开槽|数控|刀路|工装|精加工|加工图|加工路径|"
           r"\b(?:CAM|CNC|machining|milling|turning|boring|reaming|toolpath|fixture)\b")


def intent(text):
    """Exclude forbidden operations. A real planning or audit instruction may coexist."""
    chunks=re.split(r"[，,。；;！!\n]|(?:但是|但(?=请)|仍需|同时要求|\byet\b)|"
                    r"(?:并且|并|且|同时|然后|另请|再|、)(?=(?:请|需)?(?:核查|审查|评估|选型|制定|安排|复核|规划|检查|校核|验证|选刀|比较))",
                    text,flags=re.I)
    ban=(r"(?:禁止|不准|不得|无需|不允许|不要|不做|不启动|仅限查证|不涉及|不进行|未授权|"
         r"不开始|暂不|不直接|暂停|不生成|不输出|不开展|不执行|不安排|暂缓|不再|do not|must not|no production|no machining)")
    editing=r"翻译|译成|译为|排序|排版|错别字|标点|行距|改名|重命名|拼写|translate|formatting|typo"
    return "，".join(re.split(ban,c,maxsplit=1,flags=re.I)[0] for c in chunks
                    if not re.search(editing,c,re.I))


def machining(text,paths=()):
    return bool(re.search(CUTTING,intent(text),re.I) or
                {Path(p).suffix.lower() for p in paths} & CAM)


def selection_intent(text):
    active=intent(text)
    return bool(machining(active) and re.search(
        r"核查|审查|评估|选型|编排|选择|比较|验证|制定|安排|复核|检查|选刀|工序设计|"
        r"plan|evaluate|verify|compare",active,re.I))


def plan(text,paths):
    """Generate the relevant actions before approval, not a separate sign-off form."""
    steps=[
        ("basis","核定版本与安装基准","原模型、接口、材料状态、余量、公差链、装夹与工序基准","先用有界候选比较，缺项按节点保留"),
        ("process","比较工艺路径","材料、毛坯、工序可达性、定位与夹持变形、量测能力","区分前道余料与最终设计，考虑换向或换工艺"),
    ]
    if machining(text,paths):
        steps.extend([
          ("source","主动选完整刀具总成与替代","刀厂目录与手册、具体型号、刀片、刀体或刀杆、夹头、接口和装夹原点",
           "未知库存或设备时选带条件的可购候选。登记版本和适用范围，禁止假定已配备"),
          ("limits","核对切削与设备工作域","材料批次、硬度、刀具等级、推荐切削区、余量、最高转速、功率、刚度与排屑",
           "按统一单位取交集，分清每齿和每转。无交集换方案，缺实参不给上机值"),
          ("path","前置仿真","当前余料、刃部覆盖、进退与转姿、主轴鼻端、夹具和量具、过切和残料",
           "先查几何包络，按工序更新毛坯。来料、刀路、后处理和机床模型齐备才核全机"),
          ("open","遵循项目指定的验证工具","指定主验证平台时开源只作对照，未指定时先查开源可复用工具，核功能、源码、版本、环境、许可证和实际运行",
           "只把未覆盖的刀型、夹具、循环或轴系交给下一层"),
          ("maker","补查原厂工具","刀具厂选型和总成、机床厂或控制器厂商模拟器，核对目标配置与授权",
           "工具库、刀路查看、去料、控制器解释和机床防碰分别验"),
          ("commercial","保留商业候选","按相同对象核商业 CAM 及独立验证软件的机床包、控制器、授权和成本",
           "无合法环境只保留候选。不得付费、上传或借助未授权许可"),
          ("probe","按能力逐项检验","同版软件、同类运动与几何。分别给出应检出的干涉、应通过的路径和原始运行记录",
           "漏报、误报、对象不支持或未执行均不得声称获证。对照通过仍须回到本件"),
        ])
    steps.append(("review","交给审图与复查","先独立定审查条件，再以同版总成核图模料表、可测性与试件",
                  "重开受影响的工序、形位、装配和检验。几何、仿真、签审与实物分开"))
    return "item\taction\tevidence\tfallback\ttransfer\n"+"".join(
        "\t".join((*s,"NO_TRANSFER"))+"\n" for s in steps)


def probe(root,row):
    """Test the ability to distinguish interference (>0) vs clearance (=0).

    Both controls must be traceable to the same run table and supported object.
    A test qualifies only this evidence pair. It cannot prove an entire machine.
    """
    require(set(row)==set(MAP) and all(v and not re.search(r"[\t\r\n]",v) for v in row.values()),"MAP_FORMAT")
    require(row["tier"] in TIERS,"UNKNOWN_TIER")
    require(row["access"] in ("available","unverified","unavailable"),"UNKNOWN_ACCESS")
    if row["access"]!="available":
        return "UNVERIFIED_ACCESS" if row["access"]=="unverified" else "NOT_AVAILABLE"
    if row["log"]=="-":
        return "NOT_RUN"
    require(all(v not in ("-","?") for v in row.values()),"INCOMPLETE_BINDING")
    require(Path(row["log"]).name==row["log"] and row["hit"]!=row["clear"],"INVALID_PROBES")
    path=root/row["log"]
    require(not path.is_symlink() and path.is_file() and path.stat().st_size<=4*1024*1024,"MISSING_TRIAL")
    data=path.read_bytes()
    require(sha256(data).hexdigest()==row["sha256"],"TRIAL_DRIFT")
    reader=csv.DictReader(data.decode().splitlines(),delimiter="\t",strict=True)
    keys=reader.fieldnames or []
    require(len(set(keys))==len(keys) and row["case_key"]!=row["value_key"] and
            {row["case_key"],row["value_key"]}<=set(keys),"TRIAL_COLUMNS")
    values={}
    scopes={}
    for test in reader:
        label=test[row["case_key"]]
        require(None not in test and None not in test.values() and label and label not in values,"AMBIGUOUS_TRIAL")
        values[label]=test[row["value_key"]]
        if "toolType" in test:
            scopes[label]=test["toolType"]
    require({row["hit"],row["clear"]}<=set(values),"MISSING_CONTROL")
    if scopes:
        require(scopes[row["hit"]]==scopes[row["clear"]]==row["scope"],"SCOPE_MISMATCH")
    try:
        hit,clear=(Decimal(values[row[k]]) for k in ("hit","clear"))
    except (InvalidOperation,TypeError) as exc:
        raise ValueError("TRIAL_NUMBER") from exc
    require(hit.is_finite() and clear.is_finite() and min(hit,clear)>=0,"INVALID_OBSERVATION")
    if not hit:
        return "MISSED_INTERFERENCE" if not clear else "REVERSED_CONTROLS"
    return "FALSE_ALARM" if clear else "DISTINGUISHED_CONTROLS_ONLY"


def evaluate(folder):
    """No arbitrary file access or tool launch. Evidence lives in an isolated subdirectory."""
    group=folder/"verification"
    mapping=group/"probes.tsv"
    if not mapping.exists():
        return None
    require(not group.is_symlink() and not mapping.is_symlink() and mapping.stat().st_size<256*1024,"BAD_MAPPING")
    with mapping.open(encoding="utf8") as stream:
        reader=csv.DictReader(stream,delimiter="\t",strict=True)
        require(reader.fieldnames==MAP,"MAP_HEADER")
        records=list(reader)
    require(0<len(records)<=100,"SCOPE_LIMIT")
    seen=set()
    tiers={}
    facts=[]
    for r in records:
        require(None not in r and all(r.values()),"MISSING_DATA")
        key=tuple(r[k] for k in ("software","build","operation","capability","scope"))
        pair=(key,r["sha256"],r["hit"],r["clear"])
        require(pair not in seen,"DUPLICATE_CONTROL")
        require(tiers.setdefault(key,r["tier"])==r["tier"],"TIER_CONFLICT")
        seen.add(pair)
        try:
            state=probe(group,r)
        except (OSError,ValueError,csv.Error,KeyError) as exc:
            state="BLOCKED_"+(str(exc) if re.fullmatch("[A-Z_]+",str(exc)) else type(exc).__name__)
        facts.append((key,r["tier"],state,r["hit"],r["clear"]))
    result=[]
    # A single convenient pair cannot erase an additional missed hit or false
    # alarm for the same build, operation, check and object.
    incomplete={k for k,_,s,_,_ in facts if s!="DISTINGUISHED_CONTROLS_ONLY"}
    for key,tier,state,hit,clear in sorted(facts,key=lambda x:TIERS.index(x[1]) if x[1] in TIERS else 3):
        available=[TIERS.index(t) for k,t,_,_,_ in facts if k[2:]==key[2:] and k not in incomplete]
        priority="NOT_DEMONSTRATED"
        if key not in incomplete:
            priority="FIRST_REVIEW" if TIERS.index(tier)==min(available) else "ALTERNATIVE"
        elif state=="DISTINGUISHED_CONTROLS_ONLY":
            priority="WITHHELD_OTHER_CONTROL"
        result.append((*key,tier,hit,clear,state,priority,"NO_TRANSFER"))
    return "software\tbuild\toperation\tcapability\tscope\ttier\thit\tclear\tobserved\tpriority\ttransfer\n"+"".join(
        "\t".join(r)+"\n" for r in result)
