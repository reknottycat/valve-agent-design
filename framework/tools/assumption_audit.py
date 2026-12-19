"""Source-first review for WF-001. No inference of approval from text or hashes.

The reviewer supplies object-specific reasoning before comparison. A small,
independent scan also retains explicit alternatives in the input when the
entire corresponding branch is missing from the analyst's proposal.
"""
from hashlib import sha256
from pathlib import Path
import re

from decision_review import distinct, review, READINGS, TASKS, TRIALS
from research_trace import FIRST, UPDATE, cited, impacts, initial, require, table
import review_cycle as rc

CONDITIONS = "id reader input origin anchor purpose premise expected counter effect minimum joint"
ASSESS = "id node targets issue finding anchor event asof probe"
SCOPE = "purpose software model parameters batch state output"
USAGE = "id phase parent at " + SCOPE + " override reason source sha256 anchor"
REPORT = ("id reader origin anchor purpose premise expected counter effect minimum joint "
          "match coverage issue finding binding event asof probe evidence reopen unaffected decision boundary")
PHASES = {"DOCUMENT", "TRIAL", "RUN", "DECISION"}
UNKNOWN = {"-", "?", "NA", "N/A", "UNKNOWN", "TBD", "未核", "未知", "不明", "无记录", "待定"}
LENS = Path(__file__).resolve().parents[1]/"review/assumption-lens.md"
BRIEF = """
关键假设审计已启动。首稿与原始资料复核分开。只把 assumption-input/ 交给原始资料审查者。
先封两方原稿，第一次 record 自动对照。没有可用的隔离审查者时仍用同一方法自查，reader 填 SELF。
条件表放 case/conditions.tsv，后续在同一 later.md 处置，用 case/assessment.tsv 关联。
见 framework/docs/assumption-audit.md。没有独立返回不得声称独立审查。
"""


def digest(data):
    return sha256(data).hexdigest()


def packet(raw):
    return {"original.md": raw,
            "readme.md": LENS.read_bytes() + b"\noriginal.md SHA-256 = " + digest(raw).encode() + b"\n"}


def lines(fields, rows):
    return "\t".join(fields.split())+"\n"+"".join(
        "\t".join(row[k] for k in fields.split())+"\n" for row in rows)


def raw_view(case):
    """This step has no graph argument and reads no draft or later observations."""
    raw = (case/"main.md").read_bytes()
    path = case/"conditions.tsv"
    original = raw.decode()
    proposals = rc.table(path, CONDITIONS) if path.is_file() else {}
    for p in proposals.values():
        token=p["reader"].upper()
        if token=="SELF":
            p["reader"]="SELF"
        require(token not in UNKNOWN | {"SCAN","NONE","NULL","ANONYMOUS","REVIEWER","UNASSIGNED","PENDING"}
                and any(c.isalnum() for c in token), "INVALID_READER")
    require(len({p["reader"] for p in proposals.values()}) <= 1, "MIXED_REVIEWERS")
    seen = set()
    for key, p in proposals.items():
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_]*", key) and
                re.fullmatch("[A-Za-z0-9_.-]{1,80}", p["reader"]), "BAD_LENS_ID")
        require(p["input"] == digest(raw), "LENS_INPUT_DRIFT")
        require(p["origin"] in {"EXPLICIT","NECESSARY","HYPOTHESIS"}, "BAD_ORIGIN")
        require(cited(p["anchor"],original), "UNBOUND_CONDITION "+key)
        require(all(p[k].upper() not in UNKNOWN for k in ("purpose","premise","expected","counter","effect","minimum"))
                and distinct(p["expected"],p["counter"]), "MISSING_REFUTATION "+key)
        joint = rc.ids(p["joint"])
        require(len(joint)!=1 and set(joint)<=seen, "BAD_COMBINATION "+key)
        seen.add(key)
    return proposals


# A deliberately narrow syntactic fallback. A cue never proves a branch
# is physically necessary or that it has been considered in a different form.
ALTERNATIVE = re.compile(
    r"(?:另分|分为|分成|分别(?:按|取|考虑|采用|检验)|可选用|二选一[，, ]*|(?:either|choose between) )"
    r"(?P<a>[^，,。;；\t\n]{1,38}?)(?:或者|或| or | and )(?P<b>[^，,。;；\t\n]{1,38})", re.I)


def aligned(a,b):
    return min(len(a.strip()),len(b.strip()))>=4 and (a in b or b in a)


def alternatives(raw, proposals):
    explicit = []
    for i, line in enumerate(raw.splitlines(),1):
        for n,m in enumerate(ALTERNATIVE.finditer(line),1):
            a,b=m["a"].strip(), m["b"].strip()
            part=m[0].strip()
            if (not distinct(a,b) or raw.count(part)!=1 or
                    any(part in r["anchor"] for r in proposals.values())):
                continue
            explicit.append(dict(id=f"source-{i}-{n}",reader="SCAN",origin="CUE",anchor=part,
                    purpose="检查原始分支是否会改变本次决定", premise=part,
                    expected="单独核对 "+a, counter="改为 "+b+" 后，原结论是否仍成立",
                    effect="需判别两个分支对目标的影响",minimum="对照同版两种状态及实际采用状态",joint="-"))
    return explicit


def input_evidence(case, r):
    """A literal locator alone does not prove that a configuration was used.

    Preserve native files. An exact event row is needed for a machine match;
    manually summarized or differently structured logs remain for review.
    """
    root = case.parent/"verification"
    name = r["source"]
    if name=="-" and r["sha256"]=="-" and r["anchor"]=="-":
        return False
    f=root/name
    require(Path(name).name==name and not root.is_symlink() and
            f.is_file() and not f.is_symlink() and f.stat().st_size<=16*1024*1024,
            "MISSING_USE_SOURCE "+r["id"])
    body=f.read_bytes()
    require(digest(body)==r["sha256"], "USE_SOURCE_DRIFT "+r["id"])
    raw=body.decode("utf-8-sig")
    require(cited(r["anchor"],raw), "USE_LOCATOR_DRIFT "+r["id"])
    keys=USAGE.split()[:-3]
    data=raw.splitlines()
    return (data[0].split("\t")==keys and
            sum(line.split("\t")[0]==r["id"] for line in data[1:])==1 and
            any(r["anchor"] in line and line.split("\t")==[r[k] for k in keys] for line in data[1:]))


def timeline(case):
    path=case/"usage.tsv"
    records=rc.table(path,USAGE) if path.is_file() else {}
    for key, row in records.items():
        require(row["phase"] in PHASES and key!=row["parent"],"INVALID_PHASE "+key)
        row["stamp"]=None if row["at"]=="-" else rc.parse_time(row["at"])
        row["pinned"]=input_evidence(case,row)
    return records


def unverified_fields(events):
    """Flag attributed metadata even when a trial is already excluded from use.

    A file digest and text locator authenticate a source, not the analyst's
    interpretation. Only the pinned native event row gives structural support.
    """
    for key, row in events.items():
        if not row["pinned"]:
            supplied=[k for k in ("at",*SCOPE.split(),"override","reason") if row[k].upper() not in UNKNOWN]
            if supplied:
                yield key,row["phase"],",".join(supplied)


def binding(events, selected, purpose, asof):
    """Never promote publication, trial, execution or later facts to adoption."""
    if selected=="-":
        return "NO_DECISION_RECORD"
    require(selected in events, "UNKNOWN_USE_EVENT "+selected)
    end=events[selected]
    if end["phase"]!="DECISION":
        return end["phase"]+"_ONLY"
    run=events.get(end["parent"])
    if not run or run["phase"]!="RUN":
        return "NO_ACTUAL_RUN"
    if asof=="-" or not end["stamp"] or not run["stamp"]:
        return "UNKNOWN_TIME"
    if not run["stamp"]<=end["stamp"]<=rc.parse_time(asof):
        return "TIME_MISMATCH"
    for k in SCOPE.split():
        if any(row[k].upper() in UNKNOWN for row in (run,end)):
            return "UNKNOWN_"+k.upper()
        if run[k]!=end[k] or k=="purpose" and end[k]!=purpose:
            return "MISMATCH_"+k.upper()
    for row in (run,end):
        if row["override"]!="NONE":
            return ("OVERRIDE_UNEXPLAINED" if row["reason"].upper() in UNKNOWN
                    or row["override"].upper() in UNKNOWN else "OVERRIDE_REVIEW")
    if not run["pinned"] or not end["pinned"]:
        return "UNVERIFIED_ORIGINAL"
    return "MATCHED_RECORDS"


def observed(case, node, event, condition, target):
    """Require an actual, scope-matched observation of the declared test.

    The trace may consistently point to the wrong output, or point to a real
    counterexample. Reuse WF's observation and counterexample checks first.
    """
    path=case/"readings.tsv"
    if not path.is_file():
        return "MISSING_OBSERVATION"
    reports=[r.split("\t") for r in review(case.parent,"impact",case=case).splitlines()[1:]]
    checks={row[1]:row[8] for row in reports if row[0]==node}
    if any(result in {"CHALLENGE_PREMISE","REOPEN_BOTH","CONFLICTING_OBSERVATIONS"}
           for result in checks.values()):
        return "OBSERVED_COUNTEREXAMPLE"
    if "SCOPE_MISMATCH" in checks.values():
        return "MISMATCH_OBSERVATION"
    if target not in checks:
        return "UNKNOWN_PROBE"
    # Natural-language paraphrases are left for adjudication. Neither a
    # matching hash nor a hand-labelled value determines the polarity.
    trial,=[t for t in table((case/"trials.tsv").read_text(),TRIALS) if t[1]==target]
    task,=[t for t in table((case/"tasks.tsv").read_text(),TASKS) if t[0]==node]
    pair=[condition["expected"],condition["counter"]]
    if pair not in (trial[9:11],task[4:6]):
        return "MISMATCH_DIRECTION" if pair[::-1] in (trial[9:11],task[4:6]) else "UNVERIFIED_DIRECTION"
    for row in table(path.read_text(),READINGS):
        probe,revision,state,_,_,_,_,name,pin,_=row
        if probe!=target or pin!=event["output"]:
            continue
        if (revision,state)!=(event["model"],event["state"]):
            return "MISMATCH_OBSERVATION"
        lines=(case.parent/"verification"/name).read_text(encoding="utf-8-sig").splitlines()
        if (not lines or lines[0].split("\t")!=READINGS.split("\t")[:7] or
                [v.split("\t") for v in lines[1:] if v.startswith(probe+"\t")]!=[row[:7]]):
            return "UNVERIFIED_CATEGORY"
        if checks[probe]=="CHALLENGE_RIVAL":
            return "MATCHED_RECORDS"
    return "NO_SUPPORTING_OUTPUT"


def compare(case, stage):
    """Compare two frozen views; semantic disposition is explicit and never a release."""
    source=(case/"main.md").read_text()
    lens=raw_view(case)
    cues=alternatives(source,lens)
    first=(case/"first.tsv").read_text()
    nodes=initial(first,source)
    checks={k:a for k,t,_,a,_ in table(first,FIRST) if t in {"risk","link","check"}}
    pick=next(k for k,(t,_) in nodes.items() if t=="pick")
    def references(name,header):
        p=case/name
        return {r[0] for r in table(p.read_text(),header)} if p.is_file() else set()
    tasks=references("tasks.tsv",TASKS)
    trials=references("trials.tsv",TRIALS)
    mappings,events,actions,later={},{},{},""
    if stage!="first":
        later=(case/"later.md").read_text()
        events=timeline(case)
        if (case/"assessment.tsv").is_file():
            mappings=rc.table(case/"assessment.tsv",ASSESS)
            require(mappings.keys()<=(set(lens)|{c["id"] for c in cues}),"UNKNOWN_CONDITION")
        if stage=="update":
            actions={k:a for k,a,_,_ in table((case/"update.tsv").read_text(),UPDATE)}
    rows,roots,unresolved={},set(),[]
    for p in [*lens.values(),*cues]:
        key=p["id"]
        matches=[k for k,a in checks.items() if aligned(p["anchor"],a)
                 and (p["origin"]!="CUE" or p["anchor"] in a)]
        # Text overlap is a suggestion. It cannot close an implicit premise.
        node=matches[0] if len(matches)==1 else "-"
        finding="UNASSESSED"
        binding_state="NOT_CHECKED"
        r=mappings.get(key)
        issue=event=asof=evidence=probe="-"
        if r:
            node, issue, event, asof, evidence=(r[k] for k in ("node","issue","event","asof","anchor"))
            probe=r["probe"]
            require(node=="-" or node in checks,"NOT_RESEARCH_NODE "+key)
            require(issue=="-" or re.fullmatch(r"ER-[a-zA-Z0-9_.-]+",issue),"BAD_ISSUE "+key)
            require(cited(evidence,later),"UNBOUND_ASSESSMENT "+key)
            finding=r["finding"]
            require(finding in {"SUPPORTED","LIMITED","OPEN","CONFLICT","OUTSIDE"},"BAD_FINDING "+key)
            if asof!="-":
                rc.parse_time(asof)
            binding_state=binding(events,event,p["purpose"],asof)
            targets=set(rc.ids(r["targets"]))
            require(targets<=nodes.keys(),"BAD_TARGET "+key)
            if finding=="SUPPORTED":
                require(node!="-" and p["origin"] not in {"CUE","HYPOTHESIS"},"UNSUPPORTED_CLAIM "+key)
                if binding_state=="MATCHED_RECORDS":
                    binding_state=observed(case,node,events[event],p,probe)
                if binding_state!="MATCHED_RECORDS":
                    finding="EVIDENCE_GAP"
            if finding=="OUTSIDE":
                require(event=="-" and not targets, "OUTSIDE_WITH_EFFECT "+key)
            # Never allow a scope mismatch to be presented as positive evidence.
            if binding_state.startswith(("MISMATCH_","TIME_MISMATCH","OBSERVED_COUNTEREXAMPLE")):
                finding="CONFLICT"
        else:
            targets=set()
            unresolved.append(key)
        if node=="-":
            # An unconfirmed hypothesis is not an omission in the delivered product.
            coverage=("NO_UNIQUE_ANCHOR" if not r or finding=="OUTSIDE" else
                      "NEW_HYPOTHESIS" if p["origin"]=="HYPOTHESIS" else
                      "UNRESOLVED_CUE" if p["origin"]=="CUE" else "OMITTED")
        else:
            coverage=("NO_TASK" if node not in tasks else "NO_TRIAL" if node not in trials else
                      "DECLARED" if r else "ANCHOR_ONLY")
        if r and finding=="SUPPORTED" and coverage!="DECLARED":
            finding="EVIDENCE_GAP"
        affected=set()
        if finding not in {"SUPPORTED","OUTSIDE"}:
            if node!="-":
                targets.add(node)
            if not targets:
                targets.add(pick)
        # A joint premise cannot be stronger than a part it needs.
        for prior in rc.ids(p["joint"]):
            if rows[prior]["finding"]!="SUPPORTED" and finding=="SUPPORTED":
                finding="EVIDENCE_GAP"
                targets.add(node)
        if finding not in {"SUPPORTED","OUTSIDE"}:
            affected={k for k,_,_,_,_,flag in impacts(nodes,targets,{}) if flag=="REOPEN"}
            if stage!="first":
                roots.update(targets)
        elif finding=="SUPPORTED":
            require(not targets or {node}==targets,"INCONSISTENT_TARGET "+key)
        if actions:
            require(not any(actions.get(k)=="keep" for k in affected),"UNREVIEWED_ASSUMPTION "+key)
        rows[key]=dict(p,match=node,coverage=coverage,issue=issue,finding=finding,
                       binding=binding_state,event=event,asof=asof,probe=probe,evidence=evidence,
                       reopen=",".join(k for k in nodes if k in affected) or "-",
                       unaffected=",".join(k for k in nodes if k not in affected) or "-",
                       decision=",".join(k+"="+actions[k] for k in nodes if k in affected and k in actions) or "-",
                       boundary="NO_TRANSFER")
    reader=next(iter(lens.values()))["reader"] if lens else "-"
    status=("MISSING_VIEW" if not lens else "PENDING_DISPOSITION" if unresolved else
            "SELF_REVIEW" if reader=="SELF" else "DECLARED_READER")
    return lines(REPORT,rows.values()),roots,status


def check_return(case, eligible):
    """A declared author is not a credential. Only the owning round may use an extra reader."""
    active=raw_view(case)
    if not active:
        return "MISSING_VIEW"
    reader=next(iter(active.values()))["reader"]
    require(reader=="SELF" or eligible,"ADDITIONAL_READER_NOT_ALLOWED")
    return reader


def receipt(folder, stage, *, verify=False):
    result,roots,status=compare(folder/"case",stage)
    path=folder/("assumption-"+stage+".tsv")
    if verify:
        require(not path.is_symlink() and path.read_bytes()==result.encode(),"ASSUMPTION_REPORT_DRIFT "+stage)
    else:
        with path.open("xb") as f:
            f.write(result.encode())
    if stage=="update":
        for key,phase,fields in unverified_fields(timeline(folder/"case")):
            print("ASSUMPTION_USE_REVIEW",key,phase,"VERIFY_FIELDS",fields,
                  "原件未逐字段对应，须核对原始工况，缺证填未知 NO_TRANSFER")
    print("ASSUMPTIONS",stage,status,"REOPEN",",".join(sorted(roots)) or "-",
          "SHA256",digest(result.encode()),path,"NO_TRANSFER")
    if stage=="first":
        for line in result.splitlines()[1:]:
            row=dict(zip(REPORT.split(),line.split("\t")))
            if row["coverage"]!="ANCHOR_ONLY":
                print("ASSUMPTION_CHECK",row["id"],row["coverage"],row["anchor"][:90],"NO_TRANSFER")
    return status
