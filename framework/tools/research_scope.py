"""Method relevance on top of the versioned local text index. No IO or network calls."""
import re
from pathlib import Path

import research_sources as sources

# Pressure and tolerance are shared words. A numerical question needs a direct
# numerical reference in the cited lines, not just a dimensional tolerance table.
NUMERIC = re.compile(
    r"初残差|末残差|方程.{0,9}(?:收敛|容差|残差)|内层.{0,8}(?:修正|求解|迭代)|"
    r"(?:迭代|求解|数值|离散|收敛).{0,10}(?:误差|精度|残差|容差|收敛|步数|停止|稳定)|"
    r"压力(?:内解|修正)|线性求解|残差控制|收敛判据|求解迭代|迭代(?:次数|修正|解)|"
    r"\b(?:relTol|residualControl|initialResidual|linear solver|convergence criteri\w*|"
    r"(?:equation|solver|initial|final|normalized|iteration) residuals?|iterative convergence)\b",re.I)
EVIDENCE = re.compile(
    r"迭代|收敛|求解器|残差|离散方程|线性求解|非线性求解|"
    r"\b(?:initialResidual|finalResidual|residualControl|relTol|solverPerformance|"
    r"linear solvers?|iteration[s]?|iterative|convergence|residuals?(?!\s+(?:stress|strain|life|stock|thickness|material)))\b|"
    r"\b\w+Eqn\.(?:solve|flux)\s*\(|\bcontinuityErrors\s*\(",re.I)
VOCAB = (" convergence residuals iteration initialResidual finalResidual residualControl "
         "solverPerformance relTol solve flux continuityErrors")
DIMENSION = re.compile(r"尺寸|[直内外]径|装配|间隙|同轴|机械公差|配合|dimensional|diameter|clearance|mechanical tolerance",re.I)
RELAX = re.compile(r"松弛|under[ -]?relaxation|relaxation factor",re.I)
# Data paths, steady/transient formulations and spatial localization are
# not evidence of tool travel, mechanical vibration or a support constraint.
FLUID = re.compile(r"湍流|涡量|面通量|通量平衡|流场|速度场|流体域|流体网格|"
                   r"\b(?:CFD|turbulen\w*|vorticity|velocity field|face flux|finite volume)\b", re.I)
DIRECT = {
    "access": r"刀具|刀柄|刀杆|碰撞|干涉|可达|夹具|机械行程|tool(?:path|ing)?|collision|swept volume",
    "vibration": r"振动|共振|模态|振型|加速度计|结构响应|vibration|resonan|modal|accelerometer",
    "constraint": r"约束|限位|支承|支撑|支点|定位销|定位面|constraint|restraint|support|retention",
}
METROLOGY = re.compile(r"量测|量具|测头|探针|取样位置|轮廓测量|尺寸检验|检验覆盖|"
                       r"\b(?:metrology|profilometer|inspection coverage|probe tip|gaging)\b", re.I)


def circular_sampling(text):
    return (re.search(r"圆周|周向|圆孔|内孔|孔壁|圆度|圆柱|\b(?:circular|bore|cylindrical|roundness)\b",text,re.I)
            and re.search(r"离散点|抽样|采样|布点|测点|\b(?:sampling|measurement points)\b",text,re.I)
            and (METROLOGY.search(text) or re.search(r"量测|测量|测点|measurement|CMM",text,re.I)))
CONTENTS = re.compile(r"(?:(?:\.\s*){6,}|…{3,})\s*\d+(?:[-.]\d+)*\s*$")
DECLARATION = re.compile(r"^\s*(?:(?:const|virtual|inline|static|extern)\s+)*(?!return\b)[a-z_]\w*(?:<[^;()]+>)?[&*]?\s+"
                         r"[A-Za-z_]\w*\([^{};]*\)(?:\s+const)?\s*(?:=\s*0)?\s*;",re.I)


def method_evidence(lines,source):
    """Filter obvious declarations and diagnostics. A hit still needs branch verification."""
    code=Path(source).suffix.casefold() in {".c",".cpp",".h",".hpp",".cc"}
    for line in lines:
        if code:
            line=re.sub(r'"(?:[^"\\]|\\.)*"|//.*$',"",line)
            if DECLARATION.search(line) or not re.search(r"[(=]",line):
                continue
        if EVIDENCE.search(line):
            return True
    return False


def topics(request,queries):
    tags=sources.topics(request,queries)
    text=" ".join(q for _,q in queries)
    if FLUID.search(text):
        tags=["flow"]+[k for k in tags if k!="flow" and
                       (k not in DIRECT or re.search(DIRECT[k],text,re.I))]
        if re.search(r"通量|守恒|离散化|面向量|净差|\b(?:flux|conservation|discretization)\b", text, re.I):
            tags.insert(0,"flux_balance")
    if METROLOGY.search(text):
        tags=["inspection","measurement"]+[k for k in tags if k not in ("inspection","measurement")]
        if not re.search(DIRECT["access"],text,re.I) and "access" in tags:
            tags.remove("access")
    if any(circular_sampling(q) for _,q in queries):
        tags=["circular_sampling","inspection"]+[k for k in tags if k!="inspection"]
    if NUMERIC.search(text):
        # A fixed setting from the surrounding instructions must not select a
        # different reference when none of the open questions is about it.
        tags=[t for t in tags if (t!="geometry" or DIMENSION.search(text)) and
              (t!="relaxation" or RELAX.search(text))]
        if "convergence" not in tags:
            tags.insert(0,"convergence")
    if len(queries)==1 and sources.screw_motion(text) and not NUMERIC.search(text):
        # A drive can be explicitly coupled to a bolted joint. Do not infer
        # preload or cutting tool access from 'thread' or 'travel' alone.
        if not re.search(r"螺栓|预紧|夹紧|拧紧|bolt|preload|clamp",text,re.I):
            tags = [k for k in tags if k!="fastener"]
        if not re.search(DIRECT["access"],text,re.I):
            tags = [k for k in tags if k!="access"]
        tags.insert(0,"screw_motion")
    return tags


def find(queries,documents,limit=4,*,topics=()):
    """Leave non-numerical nodes intact. Return candidate passages, never a design value."""
    if "circular_sampling" in topics:
        queries=[(k,q+" circular sampling uncertainty measurement points" if circular_sampling(q) else q)
                 for k,q in queries]
        topics=[t for t in topics if t not in {"cutting","manufacture"}]
    if "screw_motion" in topics:
        queries=[(k,q+" power screw lead angle rotation displacement torque self locking backdrive"
                  if sources.screw_motion(q) else q) for k,q in queries]
    # Keep original line positions. The original bytes are checked separately.
    documents=((entry,"\n".join(" " if CONTENTS.search(line) else line for line in text.splitlines()))
               for entry,text in documents)
    numeric=[(k,text+VOCAB) for k,text in queries if NUMERIC.search(text)]
    if not numeric:
        return sources.find_passages(queries,documents,limit,topics=topics)
    other=[(k,text) for k,text in queries if not NUMERIC.search(text)]
    docs=list(documents)
    lines={entry["sha256"]:body.splitlines() for entry,body in docs}
    pool=sources.find_passages(numeric,docs,max(limit,16))
    relevant=[item for item in pool if method_evidence(
        lines[item[2]["sha256"]][item[3]-1:item[4]], item[2].get("source",""))]
    ordinary=sources.find_passages(other,docs,limit,topics=topics) if other else []
    # Share the same result cap across methods. Do not exclude geometry/material
    # evidence for a different question in a mixed study.
    selected=[]
    for i in range(max(len(relevant),len(ordinary))):
        for group in (relevant,ordinary):
            if i<len(group) and group[i][2]["sha256"] not in {item[2]["sha256"] for item in selected}:
                selected.append(group[i])
                if len(selected)>=limit:
                    return selected
    return selected
