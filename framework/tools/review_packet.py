"""WF-001: product comparison and review routing, without approval authority."""
import csv
import io
from pathlib import Path
import re

import design_questions as dq
import review_cycle as rc
from research_trace import require, FIRST, UPDATE, cited

BRIEF = """
先自行查受控输入、适用标准及现有方法，列可推翻首选的对照。首稿提出不同原理的方案，
通常三至五项，固定要求无需拼凑。按 framework/docs/review-packet.md 在处置阶段填
case/options.tsv，关联原问题、工序和实测或计算原件。核对 research-N/results.tsv 中的
候选线索并以原件为准。研究、工艺、外部实证待办留在对应工作线，仅将有依据的取舍提交审核。
"""
OPTIONS = "id principle disposition benefit cost counterexample source sha256 line value limit next operations"
SUMMARY = "id disposition principle benefit cost counterexample evidence limit route reason next operations boundary"
EMPTY = dq.UNKNOWN | {"未提供","待补","待确认","待查","待审核","待工程师确认","N/A","NONE"}
HANDOFF = re.compile(r"工程师|人工|用户|专家|技术部|人工处理|交人|转人|ask (?:a |the )?(?:user|engineer)",re.I)
DONE = {"REUSE_FOR_REVIEW","DOCUMENTED_FOR_REVIEW","EXCLUDED_FOR_REVIEW"}


CAM_BRIEF = """
工序核查按工序键、前序与实际装夹分开。先查材料、几何极限、毛坯、刀具总成和进退顺序，
将计划、反例和机床等输入锁定后再试验。若本轮允许整包核读，将同包 SHA256SUMS 与两张表
一起交给 start。没有 cam-binding.tsv 时只核了台账。即使读回一致也只能用作候选。
查 feature 实际位置、操作、刀位和总成，技术库须记录本次运行前后摘要，不借另一版回填。
缺项、零刀路、共用、几何反例和未证实余料分开退回。连续两次正式失败沿原问题号转独立诊断。
"""


def operations(folder, tables, process, *, manifests=None):
    """Bind separate pre-existing inventories to the raw intake, not an option count."""
    import operation_scope as oscope
    files={}
    for path,raw in tables:
        fields=set(raw.decode("utf-8-sig").split("\n",1)[0].strip().split("\t"))
        if "工序键" not in fields:
            continue
        role="results" if fields & {"核销类别","本轮已核销","候选操作键"} else "cards"
        require(role not in files, "DUPLICATE_OPERATION_SCOPE "+role)
        files[role]=(path,raw)
    if not files:
        return "MISSING" if process else "NOT_REQUESTED"
    if set(files)!={"cards","results"}:
        return "INCOMPLETE"
    for role,(src,data) in files.items():
        require(not src.is_symlink() and src.read_bytes()==data,"OPERATION_INPUT_CHANGED")
    from hashlib import sha256
    rows=oscope.audit(files["cards"][0], files["results"][0],
                      *(sha256(files[k][1]).hexdigest() for k in ("cards","results")))
    # An explicitly supplied bundle manifest authorizes this local adapter.
    # Two spreadsheets by themselves never trigger traversal of neighboring files.
    if manifests:
        import cam_binding
        root=files["cards"][0].resolve().parents[1]
        require(root in manifests and files["cards"][0].resolve()==root/cam_binding.CARDS
                and files["results"][0].resolve()==root/cam_binding.JOIN, "CAM_PACK_SCOPE")
        evidence=cam_binding.audit(root,manifest_sha=manifests[root])
        require(len(evidence)==len(rows) and all(all(a[k]==b[k] for k in a)
                for a,b in zip(rows,evidence)), "CAM_BINDING_CONFLICT")
        require(all(p.read_bytes()==data for p,data in files.values()),"CAM_INPUT_CHANGED")
        with (folder/"cam-binding.tsv").open("x",encoding="utf-8",newline="") as f:
            writer=csv.DictWriter(f,list(evidence[0]),delimiter="\t")
            writer.writeheader()
            writer.writerows(evidence)
        with (folder/"cam-source.sha256").open("x") as f:
            f.write(manifests[root]+"  SHA256SUMS\n")
    with (folder/"operation-review.tsv").open("x",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,"id part operation status next boundary".split(),delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)
    return "OPEN"


def decision_rows(folder, pending, lens, *, source_gaps=()):
    """Project staged records. No answer, evidence or success is inferred from missing data."""
    case=folder/"case"
    graph=rc.table(case/"first.tsv", FIRST)
    actions=rc.table(case/"update.tsv", UPDATE)
    plan=(folder/"packet-scope.txt").read_text().strip()
    choices={i:q for i,q in graph.items() if q["kind"]=="option"}
    path=case/"options.tsv"
    options=rc.table(path,OPTIONS) if path.is_file() else {}
    require(options.keys()<=choices.keys(),"UNPLANNED_OPTION")
    with (folder/"design-update.tsv").open(encoding="utf-8") as f:
        checks={row["id"]:row for row in csv.DictReader(f,delimiter="\t")}
    # Intake cues with ? ids are advisory, never silently converted to an approval.
    later=(case/"later.md").read_text()
    operation_ids=set()
    if plan=="OPEN":
        with (folder/"operation-review.tsv").open(encoding="utf-8-sig") as f:
            operation_ids={r["id"] for r in csv.DictReader(f,delimiter="\t")}
    dependencies={}
    for key,row in graph.items():
        parents=rc.ids(row["needs"])
        dependencies[key]=set(parents).union(*(dependencies[p] for p in parents))
    problems=list(source_gaps)
    if options.keys()!=choices.keys():
        problems.append("INCOMPLETE_OPTIONS")
    if sum(r["disposition"]=="PRIMARY" for r in options.values())!=1:
        problems.append("NO_SINGLE_RECOMMENDATION")
    if len({re.sub(r"\W+","",r["principle"]).casefold() for r in options.values()})!=len(options):
        problems.append("DUPLICATE_PRINCIPLE")
    if lens not in (None,"DECLARED_READER","SELF_REVIEW"):
        problems.append("ASSUMPTION_"+lens)
    if (folder/"assumption-update.tsv").is_file():
        with (folder/"assumption-update.tsv").open(encoding="utf-8") as fp:
            if any(r["finding"] not in {"SUPPORTED","OUTSIDE"} for r in csv.DictReader(fp,delimiter="\t")):
                problems.append("ASSUMPTION_EVIDENCE")
    if plan not in {"OPEN","NOT_REQUESTED"}:
        problems.append("PROCESS_"+plan)
    if any("SIDE_" in str(r.get("_flags","")) or "SIDE_" in str(r.get("_state","")) for r in pending):
        problems.append("SIDE_REVIEW_FIRST")
    if any(r.get("_state","")!="CLOSED" for r in pending):
        problems.append("UNRESOLVED_WORK")
    primary=[k for k,r in options.items() if r["disposition"]=="PRIMARY"]
    challenged={r["id"] for r in rc.table(case/"challenge.tsv","arm id anchor objection").values() if r["arm"]=="main"}
    if not any(challenged & (dependencies[k]|{k}) for k in primary):
        problems.append("NO_PRIMARY_CHALLENGE")
    if not checks or any(r["findings"] not in DONE for r in checks.values()):
        problems.append("CHECK_DESIGN")
    if any(r["action"] in {"open","change"} for r in actions.values()):
        problems.append("CHECK_DISPOSITION")
    # Missing a required option or its counterevidence blocks the comparison as a whole.
    seen=set()
    for k,r in options.items():
        require(r["disposition"] in {"PRIMARY","ALTERNATE","REJECT"}, "BAD_DISPOSITION "+k)
        if (actions[k]["action"]=="drop")!=(r["disposition"]=="REJECT"):
            problems.append("CONFLICT_"+k)
        if any(r[f] in EMPTY for f in OPTIONS.split() if f!="operations") or HANDOFF.search(r["next"]):
            problems.append("RESEARCH_"+k)
        anchor=actions[k]["anchor"]
        ref=(r["sha256"],r["line"],r["value"])
        if (ref in seen or not dq.evidence(folder,r) or not cited(anchor,later) or
                not any(anchor in line and r["value"] in line for line in later.splitlines())):
            problems.append("CHECK_ORIGINAL_"+k)
        seen.add(ref)
        ops=set(rc.ids(r["operations"]))
        if ops-operation_ids or (plan=="OPEN" and not ops):
            problems.append("CHECK_OPERATIONS_"+k)
        # A decision about which route to study may precede CAM evidence.
        # Never grant readiness to manufacture. The separate operation ledger stays open.
    route="AI_CONTINUE" if problems else "REVIEW_CANDIDATE"
    result=[]
    for key,choice in choices.items():
        r=options.get(key,{})
        result.append(dict(zip(SUMMARY.split(),[
            key,r.get("disposition","-"),r.get("principle",choice["claim"]),
            *[r.get(i,"-") for i in ("benefit","cost","counterexample")],
            r.get("source","-")+"#"+r.get("line","-"),r.get("limit","-"),route,
            ",".join(dict.fromkeys(problems)) or "JUDGMENT_ONLY",
            ("只审推荐顺序与取舍，不批准工序" if not problems else
             r["next"] if r and not HANDOFF.search(r["next"]) else "AI 补查原件、验证与反证后重比"),
            r.get("operations","-"),"NO_TRANSFER"])))
    return result


def render(rows):
    out=io.StringIO()
    writer=csv.DictWriter(out,SUMMARY.split(),delimiter="\t",lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def research_gaps(folder, cfg, root):
    """Read existing receipts only. No new provider requests or budget writes on preview."""
    import research_actions as worker
    import research_consult as ledger
    import subprocess
    from research_trace import cited
    if cfg["state"] not in {"REQUESTED","REUSE"}:
        return ["CHECK_"+cfg["state"]]
    git=subprocess.run(["git","-C",root,"rev-parse","--path-format=absolute","--git-common-dir"],
                       text=True,capture_output=True,check=False)
    if git.returncode:
        return ["MISSING_LEDGER"]
    directory=Path(git.stdout.strip())/"wf001-consult"/cfg["key"]
    later=(folder/"case/later.md").read_text()
    actions=rc.table(folder/"case/update.tsv",UPDATE)
    gaps=[]
    try:
        source=folder
        if cfg["state"]=="REUSE":
            import engineering_workflow as wf
            source=Path(cfg["previous"])
            old=ledger.info(source)
            require(source.is_absolute() and old["state"]=="REQUESTED" and
                    all(old[k]==cfg[k] for k in ("version","round","key")) and
                    (source/"start.sha256").read_text()==wf.manifest(source),"REUSE_BINDING")
            for stage in wf.STAGES:
                wf.audit(source,stage,(source/(stage+".pin")).read_text().strip(),False)
            for name in ("main.md","first.tsv","tasks.tsv","trials.tsv","design.tsv"):
                a,b=source/"case"/name,folder/"case"/name
                if a.exists()!=b.exists() or (a.exists() and a.read_bytes()!=b.read_bytes()):
                    return ["RECHECK_SCOPE"]
        for i in range(1,ledger.CAP+1):
            claim=directory/f"r{i}.tsv"
            if str(i)!=str(cfg["round"]) and not (source/f"question-{i}.md").exists():
                continue
            _,version,owner=claim.read_text().rstrip("\n").split("\t")
            require(version==cfg["version"] and owner==str(source.resolve()),"RESEARCH_OWNER")
            results=worker.verified_results(source,i,directory,(source/"first.pin").read_text().strip())
            if not results:
                gaps.append("CHECK_RESEARCH_RETURN")
                continue
            seen=set()
            for r in results:
                if r["status"] not in worker.KINDS:
                    continue
                worker.verify_item(r,source,i,directory,seen)
                tag="["+r["id"]+"]"
                anchor=actions[r["node"]]["anchor"]
                if (not cited(anchor,later) or later.count(tag)!=1 or
                        not any(tag in line and anchor in line for line in later.splitlines())):
                    gaps.append("DISPOSE_"+r["id"])
            if not any(r["status"] in {"PASSAGE","TEXT","OPINION","PROFILE"} for r in results):
                gaps.append("CHECK_RESEARCH_RETURN")
    except (OSError,ValueError,KeyError,csv.Error,IndexError):
        gaps.append("CHECK_RESEARCH_RECEIPT")
    return gaps
