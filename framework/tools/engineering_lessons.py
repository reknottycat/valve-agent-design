"""Local learning from frozen counterexamples. Candidates never become requirements.

Only a separately reviewed method with demonstrated positive, transfer and
negative controls is eligible for recall. The method library is a private
index in the shared Git metadata, not a global memory or component database.
"""
import csv
import hashlib
import re
from io import StringIO
from pathlib import Path
from datetime import datetime, timezone
from research_trace import require, initial, impacts, read_files
from research_consult import atom,home

COLUMNS=("fingerprint node problem possible_cause confidence trigger method opposite boundary "
         "evidence affected disposition state").split()
PROFILE="axial-envelope-v1"
WINDOW="window-sensitivity-v1"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(p):
    with p.open(encoding="utf8") as f:
        return list(csv.DictReader(f,delimiter="\t",strict=True))


def render(header,rows):
    return "".join("\t".join(str(v).replace("\t"," ").replace("\n"," ") for v in entry)+"\n"
                   for entry in [header,*rows])


def keep(path,text):
    try:
        atom(path,text)
    except FileExistsError:
        require(path.read_text()==text, "LOCAL_EVIDENCE_DRIFT")


def disputes_for(case,stage):
    """Count a measured counterexample even when the author chose another challenge."""
    objections={}
    for r in read(case/"challenge.tsv"):
        if r["arm"]=="main":
            objections.setdefault(r["id"],[]).append(r["objection"])
    receipt=case/(stage+".sha256")
    if any(s.endswith("  readings.tsv") for s in receipt.read_text().splitlines()):
        roots=read_files(case,receipt,stage)["_observation_roots"]
        for r in read(case/"first.tsv"):
            if r["id"] in roots:
                objections.setdefault(r["id"],["同版观测要求复查原前提，"+r["claim"]])
    return {k:" / ".join(dict.fromkeys(items)) for k,items in objections.items()}


def flag(folder):
    """Record unresolved objections before a failed or interrupted decision."""
    case=folder/"case"
    version=(folder/"impact.pin").read_text().strip()
    require(digest((case/"impact.sha256").read_bytes())==version,"UNVERIFIED_IMPACT")
    records=[(version,k,v,"PENDING_REVIEW") for k,v in disputes_for(case,"impact").items()]
    keep(folder/"lesson-review.tsv",render(("impact","node","issue","state"),records))
    return len(records)


def capture(folder,dest=None):
    """After core audit, gather each challenge, conflict and withdrawal once."""
    case=folder/"case"
    main=(case/"main.md").read_text()
    nodes=initial((case/"first.tsv").read_text(),main)
    version=(folder/"update.pin").read_text().strip()
    require(digest((case/"update.sha256").read_bytes())==version,"UNVERIFIED_UPDATE")
    known={}
    for line in (case/"update.sha256").read_text().splitlines():
        h,name=line.split("  ",1)
        require(Path(name).name==name and digest((case/name).read_bytes())==h,"UNVERIFIED_EVIDENCE")
        known[name]=h
    require(set(("main.md","first.tsv","later.md","challenge.tsv","update.tsv"))<=set(known),"INCOMPLETE_REVIEW")
    draft={r["id"]:r for r in read(case/"first.tsv")}
    tasks={r["id"]:r for r in read(case/"tasks.tsv")} if "tasks.tsv" in known else {}
    disputes=disputes_for(case,"update")
    items={}
    for r in read(case/"update.tsv"):
        node=r["id"]
        if node not in disputes and r["action"] not in ("drop","open","change") and not re.search(
                r"反例|失败|冲突|漏报|误报|未通过|冲撞|干涉|conflict|failed",r["reason"],re.I):
            continue
        task=tasks.get(node,{})
        issue=disputes.get(node,draft[node]["claim"])
        trigger=task.get("condition",draft[node]["anchor"])
        method=task.get("observation","待提炼")
        opposite=task.get("opposite","待构造不同预期")
        signature=digest(" ".join((issue,trigger,method,opposite)).casefold().encode())
        effects=",".join(key for key,*_,state in impacts(nodes,{node},{}) if state=="REOPEN")
        items[signature,node]=(signature,node,issue,r["reason"],"UNVERIFIED_CAUSE",trigger,method,opposite,
                               task.get("decision","本例限定"),version,effects,r["action"],"CANDIDATE_ONLY")
    keep((dest or folder)/"lessons.tsv",render(COLUMNS,items.values()))
    return len({k for k,_ in items})


def library(root,profile=PROFILE):
    require(profile in (PROFILE,WINDOW),"UNKNOWN_METHOD")
    return home(root,"methods")/profile


def verify_sources(files):
    for path,h in files:
        require(path.is_absolute() and path.is_file() and not path.is_symlink() and
                path.stat().st_size<=16*1024*1024 and digest(path.read_bytes())==h,
                "METHOD_SOURCE_CHANGED")


def check_examples(examples,profile=PROFILE,*,gates=None):
    """Execute the method on a prior case, different product and a skip control.
    A transfer exercise does not constitute an unseen or independent test."""
    import manufacturing_review as proc
    require({r["kind"] for r in examples}=={"prior","transfer","negative"} and len(examples)==3,
            "MISSING_CONTROLS")
    require(all(str(r["product"]).strip() not in {"","-","?"} for r in examples), "MISSING_PRODUCT")
    require(len({r["product"].strip().casefold() for r in examples if r["kind"]!="negative"})==2,
            "SAME_PRODUCT")
    records=[]
    inputs=[]
    prior_inputs=set()
    for row in examples:
        order=Path(row["order"]).resolve()
        motion=Path(row["segments"]).resolve() if row["segments"]!="-" else None
        supplied=[(motion,motion.read_bytes())] if motion is not None else []
        inputs.extend([order]+[p for p,_ in supplied])
        if profile==PROFILE:
            active=proc.applicable(order.read_text(),[p for p,_ in supplied])
            result=proc.screen(supplied) if active else []
            states=sorted({r[-3] for r in result})
        elif profile==WINDOW:
            import window_review as win
            active=win.applicable(order.read_text(),supplied)
            result=win.compare(supplied) if active else []
            states=sorted({r[-2] for r in result})
        else:
            raise ValueError("UNSUPPORTED_PROFILE")
        gate={"prior":"prior_regression","transfer":"unseen_product","negative":"unrelated_control"}[row["kind"]]
        if row["kind"]=="negative":
            ok=not active and row["expected"]=="SKIP"
            error="FALSE_TRIGGER"
        else:
            sample=digest(supplied[0][1]) if supplied else None
            ok=bool(active and result and row["expected"] in states and sample not in prior_inputs)
            error="DUPLICATE_POSITIVE_INPUT" if sample in prior_inputs else "MISSED_EFFECT"
            prior_inputs.add(sample)
        if gates is not None:
            gates[gate]="PASS" if ok else "FAIL"
        require(ok,error)
        records.append((row["kind"],row["product"],row["expected"]," ".join(states) or "SKIP",len(result)))
    return inputs,records


def register(root,method,examples,source,files):
    """Called explicitly after semantic review. No implicit publication at join."""
    import manufacturing_review as proc
    profile=method["method"]
    require(profile in (PROFILE,WINDOW) and all(method.get(k,"").strip() not in {"","-","?"}
            for k in ("problem","cause","uncertainty","trigger","principle","counterexample",
                      "limit","reopen","scope","reviewer")),"METHOD_CONTENT")
    require(method["scope"]=="LOCAL_RESEARCH_ONLY","RULE_ESCALATION")
    candidates=read(source)
    require(any(row["fingerprint"]==method["candidate"] and row["state"]=="CANDIDATE_ONLY"
                for row in candidates),"MISSING_ORIGIN")
    paths,results=check_examples(examples,profile)
    paths.extend([source,*files])
    if profile==PROFILE:
        paths.append(Path(proc.__file__))
    else:
        import window_review as win
        paths.extend((Path(win.__file__),Path(win.sources.__file__)))
    locked=[(p.resolve(),digest(p.read_bytes())) for p in sorted(set(paths))]
    verify_sources(locked)
    text=render(tuple(sorted(method)),[[method[k] for k in sorted(method)]])
    checks=render("kind product expected observed rows".split(),results)
    pins=render(("file","sha256"),locked)
    signature=digest((text+checks+pins).encode())
    loc=library(root,profile)/signature
    loc.mkdir(parents=True,exist_ok=True)
    for k,body in (("method.tsv",text),("controls.tsv",checks),("sources.tsv",pins)):
        keep(loc/k,body)
    keep(loc/"registered",signature+"\n")
    return signature


def challenge_sections(process, revision):
    """Try to falsify single-member clearance within the declared travel.

    A difference across components in one phase challenges the *whole path*
    inference. It does not assert that components coincide at one instant.
    Infer neither missing geometry nor a complete tool assembly.
    """
    groups={}
    for r in csv.DictReader(StringIO(process),delimiter="\t",strict=True):
        require(r["transfer"]=="NO_TRANSFER","SECTION_BOUNDARY")
        key=tuple(r[k] for k in ("input_sha256","route","revision","phase"))
        groups.setdefault(key,[]).append(r)
    results=[]
    for key,rows in groups.items():
        clear={r["member"] for r in rows if r["result"]=="CLEAR_SECTION_ONLY"}
        conflicts=[r for r in rows if r["result"]=="GEOMETRIC_CONFLICT"]
        questions=[r for r in rows if r["result"] in {"POSSIBLE_INTERFERENCE","TOUCH_OR_END_REVIEW"}]
        if conflicts:
            verdict="OTHER_MEMBER_CONFLICT" if any(clear-{r["member"]} for r in conflicts) else "CONFLICT"
        elif questions:
            verdict="OTHER_MEMBER_REVIEW" if any(clear-{r["member"]} for r in questions) else "REVIEW"
        elif not clear:
            verdict="NO_SHARED_SECTION"
        elif len({r["member"] for r in rows})==1:
            verdict="SINGLE_MEMBER_ONLY"
        else:
            verdict="DECLARED_MEMBERS_ONLY"
        refs=",".join(r["line"] for r in rows)
        challenged=",".join(sorted({r["member"] for r in conflicts+questions})) or "-"
        results.append((*key,revision,refs,",".join(sorted(clear)) or "-",challenged,verdict,"NO_TRANSFER"))
    return render(("input_sha256","route","revision","phase","method_revision","lines",
                   "clear_section","check_member","path_test","transfer"),results)


def recall(root,folder,process,*,write):
    """Only completed controls allow replay, and only on a relevant task."""
    if not (folder/"process.sha256").exists():
        return "NOT_APPLICABLE"
    # The first registered method is restricted to constant-offset cylindrical
    # travel. Quote, casting, heat-treatment, purchasing and document edits skip it.
    order=(folder/"request.md").read_text()
    if not process and not re.search(r"刀具|刀杆|刀柄|机加工|进退刀|夹具|铣|镗|钻|刀路|测头|machining|toolpath",order,re.I):
        return "NOT_APPLICABLE"
    return apply_checked(root,folder,PROFILE,process,write=write)


def series(root,folder,supplied,*,write):
    import window_review as win
    order=(folder/"request.md").read_text()
    # The order may ask about readiness without naming a stability criterion.
    # Include only the sealed first-stage questions, never later evidence.
    if not win.applicable(order,supplied) and (folder/"first.pin").is_file():
        case=folder/"case"
        pin=case/"first.sha256"
        require(digest(pin.read_bytes())==(folder/"first.pin").read_text().strip(),"FIRST_PIN_DRIFT")
        records=set(pin.read_text().splitlines())
        for name,fields in (("first.tsv",("claim",)),("tasks.tsv",("observation","opposite"))):
            if not (case/name).is_file():
                continue
            require(f"{digest((case/name).read_bytes())}  {name}" in records,"INITIAL_EVIDENCE_DRIFT")
            order+="\n"+"\n".join(r[f] for r in read(case/name) for f in fields)
    if not win.applicable(order,supplied):
        return "NOT_APPLICABLE"
    return apply_checked(root,folder,WINDOW,supplied,write=write)


def apply_checked(root,folder,profile,process,*,write):
    index=library(root,profile)
    versions=[]
    failures=[]
    for entry in sorted(index.glob("*/registered")):
        loc=entry.parent
        try:
            texts=[(loc/k).read_text() for k in ("method.tsv","controls.tsv","sources.tsv")]
            require(digest("".join(texts).encode())==loc.name==entry.read_text().strip(),"METHOD_DRIFT")
            verify_sources([(Path(r["file"]),r["sha256"]) for r in read(loc/"sources.tsv")])
            rule,=read(loc/"method.tsv")
            require(rule["method"]==profile and rule["scope"]=="LOCAL_RESEARCH_ONLY","METHOD_SCOPE")
            versions.append((rule,loc.name))
        except (OSError,ValueError,KeyError,csv.Error):
            failures.append(loc.name)
    if not versions:
        return "BLOCKED_SOURCE_CHANGED" if failures else "NO_VALIDATED_METHOD"
    if len(versions)>1:
        return "BLOCKED_VERSION_CONFLICT"
    rule,revision=versions[0]
    stem="method" if profile==PROFILE else "window"
    if profile==WINDOW:
        import window_review as win
        measurements=win.compare(process)
        require(measurements,"NO_SERIES")
        comparison=render(win.FIELDS,measurements)
        process=comparison
        result="APPLIED_WINDOW_TEST"
    elif process:
        result="APPLIED_SECTION_TEST"
        comparison=challenge_sections(process,revision)
    else:
        result="NEED_SECTIONS"
    if process:
        target=folder/(stem+"-checks.tsv")
        if write:
            keep(target,comparison)
        else:
            require(target.read_text()==comparison,"METHOD_COMPARISON_DRIFT")
    message=render(("method","revision","state","check","counterexample","boundary","affected","source_result"),
                   [(profile,revision,result,rule["principle"],rule["counterexample"],rule["limit"],
                     rule["reopen"],digest(process.encode()) if process else "-")])
    if write:
        keep(folder/(stem+"-use.tsv"),message)
    else:
        require((folder/(stem+"-use.tsv")).read_text()==message,"METHOD_USE_DRIFT")
    return result+(" OTHER_VERSIONS_STALE" if failures else "")


FAILURE_ACTIONS=("RETURN","REJECT","REOPEN")
SHARE_CONTROLS=("prior","transfer","negative")


def harvest_from_records(records,workspace=None):
    """Turn a review ledger into failure candidates. Read-only.

    A candidate is a lesson, never a requirement. It records the condition the
    failure appeared in, the counterexample that killed the attempt and the
    limit of the case, so the same mistake is not repeated elsewhere. It never
    closes the issue and never becomes a shared method on its own.
    """
    import review_cycle as rc
    records=Path(records)
    issues=rc.table(records/"issues.tsv",rc.ISSUES,empty=True)
    events=rc.table(records/"events.tsv",rc.EVENTS,empty=True)
    people=rc.table(records/"people.tsv",rc.PEOPLE)
    tasks=rc.table(records/"tasks.tsv",rc.TASKS)
    sources=rc.table(records/"sources.tsv","id label path sha256")
    rc.require(all(e["issue"] in issues for e in events.values()),"orphan event")
    rc.require(len({p["name"] for p in people.values()})==len(people),"identity reused across roles")
    valid=(rc.source_availability(sources,workspace) if workspace is not None
           else {key:True for key in sources})  # unverified, read-only structural preview
    candidates=rc.load_candidates(records,issues)
    hard=rc.load_gates(records)
    now=datetime.now(timezone.utc)
    rows=[]
    problems=[]
    for code,issue in issues.items():
        try:
            log,step=rc.review_step(issue,[e for e in events.values() if e["issue"]==code],
                                    people,tasks,sources,valid,candidates,hard,now,
                                    records=records,workspace=workspace)
            if step["state"]=="BLOCKED":
                problems.append(code+": "+step["flags"]+" "+step["resume_if"])
                continue
        except (ValueError,KeyError) as exc:
            problems.append(code+": "+str(exc)[:80])
            continue
        if log["action"] not in FAILURE_ACTIONS:
            continue
        history=[event for event,_,_ in log["history"]]
        evidence=[]
        for event in history:
            for item in event["evidence"].split(","):
                item=item.strip()
                if item and item!="-" and item not in evidence:
                    evidence.append(item)
        problem=issue["title"]
        trigger=issue["impact"]
        method=issue["next"]
        opposite=issue["accept"]
        boundary=issue["blocker"]
        # Bind reviewed examples to this failure, including same-name revised sources.
        basis=(code,log["revision"],history[-1]["id"],log["action"],problem,trigger,
               method,opposite,boundary,issue["cause"],tuple((k,sources[k]["sha256"]) for k in evidence))
        signature=digest(repr(basis).encode())
        confidence="UNVERIFIED_CAUSE" if workspace is not None else "UNVERIFIED_SOURCES"
        rows.append(dict(zip(COLUMNS,[signature,code,problem,issue["cause"],confidence,
                                       trigger,method,opposite,boundary,
                                       ",".join(evidence) or "-",trigger,log["action"],
                                       "CANDIDATE_ONLY"])))
    rows.sort(key=lambda row:(row["node"],row["fingerprint"]))
    return rows,problems


def share_controls(examples):
    """The mechanical gate before a candidate may be shared.

    A prior case must regress, a second product must not have seen the problem,
    and an unrelated control must stay silent. Whether the result may then be
    shared is a human decision; this only reports the gates.
    """
    problems=[]
    kinds={row.get("kind") for row in examples}
    if kinds!=set(SHARE_CONTROLS) or len(examples)!=3:
        problems.append("MISSING_CONTROLS")
    positive=[row for row in examples if row.get("kind") in ("prior","transfer")]
    negative=[row for row in examples if row.get("kind")=="negative"]
    if positive:
        products={str(row.get("product") or "").strip().casefold() for row in positive}
        if len(products)!=2:
            problems.append("SAME_PRODUCT")
    if any(not row.get("product") or row["product"].strip() in {"","-","?"} for row in examples):
        problems.append("MISSING_PRODUCT")
    for row in negative:
        if row.get("expected")!="SKIP":
            problems.append("FALSE_TRIGGER")
    for row in positive:
        if row.get("expected") in (None,"","-","?","SKIP"):
            problems.append("MISSED_EFFECT")
    return problems


def shareability(candidate,examples,workspace=None):
    """An expected label alone is not a result. Replay actual local controls."""
    import review_cycle as rc
    problems=share_controls(examples)
    if candidate.get("confidence")=="UNVERIFIED_SOURCES":
        problems.append("UNVERIFIED_SOURCES")
    gates=dict.fromkeys(("prior_regression","unseen_product","unrelated_control","effect_check"),"UNKNOWN")
    if not problems:
        try:
            profiles={r.get("method") for r in examples}
            require(workspace is not None and len(profiles)==1 and profiles <= {PROFILE,WINDOW},
                    "MISSING_REPLAY_INPUT")
            prepared=[]
            for row in examples:
                require(row.get("order") and row.get("segments"),"MISSING_REPLAY_INPUT")
                item=dict(row)
                for key in ("order","segments"):
                    if key=="segments" and item[key]=="-":
                        continue
                    path=rc.local_source(Path(workspace).resolve(),item[key])
                    require(path.is_file() and 0<path.stat().st_size<=16*1024*1024,
                            "MISSING_REPLAY_INPUT")
                    item[key]=path
                prepared.append(item)
            check_examples(prepared,profiles.pop(),gates=gates)
            gates["effect_check"]="PASS"
        except (OSError,ValueError,KeyError,csv.Error,ImportError) as exc:
            if "FAIL" in gates.values():
                gates["effect_check"]="FAIL"
            problems.append(" ".join(str(exc).split())[:120])
    state="READY_FOR_HUMAN_DECISION" if not problems else "BLOCKED"
    return {"candidate":candidate.get("node","-"),"fingerprint":candidate.get("fingerprint","-"),
            "state":state,"problems":",".join(problems) or "-",
            "gates":gates,"decision":"HUMAN_REQUIRED"}
