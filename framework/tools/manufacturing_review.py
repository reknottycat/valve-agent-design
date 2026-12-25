"""Front-load manufacturing review. Axial swept clearance only, never an NC program."""
import csv
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path
import re

from drawing_gate import CAM as CUT, PROCESS_FAMILY
from research_trace import require

# Dimensions are in mm. One combination of tool member, motion and finished or
# stock corridor per row. The same operation may contain multiple members.
HEADER = ("route revision phase member shape start_z end_z z_lo_rel z_hi_rel "
          "radius axis_offset window_lo window_hi clear_radius basis").split()
TARGET = r"生产准备|铸造|锻造|下料|试制|刀路|制造|machining|manufactur|fixture|toolpath|\bCAM\b|" + PROCESS_FAMILY
ACTION = r"核对|核查|(?:^|另|请)查|安排|拿到|准备|判断|制定|规划|评估|复核|选择|审查|给出|试制|校核|设计|能否|优化|请|做|排|出图|发图|plan|review|assess|design|check"
EDITOR = r"翻译|译成|排序|拼写|错别字|排版|字体|改名|术语解释|translate|typo|formatting"
PROFILES = {".step",".stp",".brep",".sldprt",".sldasm",".iges",".igs",".dxf",".fcstd"}


def applicable(text,inputs=()):
    clauses = re.split(r"[，,。；;\n]",text)
    relevant = [c for c in clauses if not re.search(EDITOR,c,re.I)]
    scoped = " ".join(relevant)
    if not scoped.strip() or re.search(r"^(?:解释|什么是|定义|what is)",scoped.strip(),re.I):
        return False
    suffixes={Path(f).suffix.lower() for f in inputs}
    planned=bool(re.search(TARGET,scoped,re.I))
    return bool(suffixes&CUT or planned and (suffixes&PROFILES or re.search(ACTION,scoped,re.I)) or
                suffixes&PROFILES and re.search(r"车间|工厂|备料|量产|打样|制样|工序",scoped))


def brief(inputs):
    kinds={Path(f).suffix.lower() for f in inputs}
    ready="已有几何附件，回读同版单位和基准。" if kinds&PROFILES else "缺实体附件，先从已知轮廓和接口做有条件筛查。"
    path="已给刀路，核对版本，离线回读，禁止下机。" if kinds&CUT else "缺实际刀路时先比较候选路径并标出假设。"
    return ("\n## 制造方案前置审查 · HOLD\n\n"+ready+path+
            "\n工艺定案、发加工图、任何实际加工之前必须先讨论下列适用项。"
            "先比较基准、两向入口、毛坯余量和夹持。按各工序当前余料检查刃部、刀杆、夹头、夹具与量具。"
            "逐一核对装入、定位、切入、工作、回撤和退出。静态可达不能证明整段可达。"
            "拿到实刀与机床条件后复核切削参数、刚度、排屑、过行程、测量及同版工厂试验。"
            "包络比较、去除仿真和实物试验分开。缺实参先做条件推演，仅悬置相关结论。"
            "变更只重开受影响的工序、装配、图页和检验项目。\n")


def row_result(r):
    require(None not in r and all(v and v.strip() and not re.search(r"[\r\n\t]",v)
                                  for v in r.values()),"MISSING_ENVELOPE_INPUT")
    require(r["shape"] in ("solid","bound"),"UNKNOWN_ENVELOPE")
    try:
        x,y,lo,hi,radius,offset,a,b,free = [Decimal(r[k]) for k in HEADER[5:-1]]
    except InvalidOperation as exc:
        raise ValueError("INVALID_MOTION_NUMBER") from exc
    values=(x,y,lo,hi,radius,offset,a,b,free)
    require(all(v.is_finite() and abs(v)<=Decimal("1e9") and
                v.as_tuple().exponent>=-12 for v in values),"NONFINITE_OR_UNSUPPORTED_MM")
    require(hi>lo and b>a and radius>0 and free>0 and offset>=0,"BAD_SEGMENT")
    start=max(min(x,y),a-hi)
    end=min(max(x,y),b-lo)
    if start>end:
        return "-","-","-","DISJOINT"
    margin=free-radius-offset
    if margin>0:
        state="CLEAR_SECTION_ONLY"
    elif margin==0 or min(max(x,y)+hi,b)==max(min(x,y)+lo,a):
        state="TOUCH_OR_END_REVIEW"
    elif r["shape"]=="solid":
        state="GEOMETRIC_CONFLICT"
    else:
        state="POSSIBLE_INTERFERENCE"
    return str(start),str(end),str(margin),state


def screen(inputs):
    result=[]
    revisions={}
    for path,data in inputs:
        if data.split(b"\n",1)[0].strip()!=b"\t".join(k.encode() for k in HEADER):
            continue
        from hashlib import sha256
        digest=sha256(data).hexdigest()
        seen=0
        for i,r in enumerate(csv.DictReader(StringIO(data.decode()),delimiter="\t",strict=True),2):
            seen+=1
            require(len(result)<10000,"MOTION_LIMIT")
            require(revisions.setdefault(r["route"],r["revision"])==r["revision"],"MIXED_MOTION_REVISION")
            item=row_result(r)
            result.append((digest,str(i),r["route"],r["revision"],r["phase"],r["member"],*item,r["basis"],"NO_TRANSFER"))
        require(seen,"EMPTY_MOTION")
    return result


def prepare(inputs):
    names="input_sha256 line route revision phase member overlap_lo overlap_hi free_mm result basis transfer".split()
    rows=screen(inputs)
    if not rows:
        return None
    return "".join("\t".join(row)+"\n" for row in (names,*rows))
