"""Compare proposed observations, not products. No executor or release side effects.

WF owns the three receipts, AR owns the questions and SR owns coverage. The
researcher supplies only the missing contrasts. All scores are ordinal.
"""
from hashlib import sha256
from pathlib import Path
import re

from research_trace import ID, FIRST, UPDATE, initial, table, require, cited

TASKS = "id\tpriority\tcondition\tobservation\texpected\topposite\tdecision"
TRIALS = ("id\tprobe\tcost\taccess\trevision\tstate\tinterface\tindicator\tmethod\t"
          "expected\trival\trival_claim\tif_expected\tif_rival")
READINGS = ("probe\trevision\tstate\tinterface\tindicator\tmethod\tobserved\t"
            "source\tsha256\tanchor")
REPORT = ("node\tprobe\tpriority\tconsequence\tpower\tcost\taccess\torder\t"
          "finding\tnext\tpurpose\treview\tboundary")
COST = ("existing","local","facility")
ACCESS = {"ready","needs_input","permission","conflict"}
BRIEF = """
先写各问题的竞争解释、适用状态、预期差异及会改变什么选择。按当前原件、
专业依据、可复用工具及同类反例核查。需要比较验证路线时，在首次 record 前
填写 case/trials.tsv，沿用 tasks.tsv 的问题。检验后再交 case/readings.tsv
和原件。按 framework/docs/engineering-workflow.md 复核 decision-first.tsv、
decision-impact.tsv 和 decision-update.tsv。资料不足时不替观测填值。
"""


def distinct(left, right):
    def compact(s):
        return re.sub(r"[\s，。；,.;!！?？]+","",s).casefold()
    return bool(compact(left) and compact(right) and compact(left)!=compact(right))


def graph(case):
    raw=(case/"first.tsv").read_text()
    nodes=initial(raw,(case/"main.md").read_text())
    ancestors={}
    for key,(kind,parents) in nodes.items():
        ancestors[key]=set(parents).union(*(ancestors[p] for p in parents))
    goals={n for n,(k,_) in nodes.items() if k=="pick"}
    options={n for n,(k,_) in nodes.items() if k=="option"}
    impact={n:sum(n in ancestors[d] for d in goals|options) for n in nodes}
    return nodes,ancestors,impact,{r[0]:r[-1] for r in table(raw,FIRST)}


def plans(case, tasks, claims):
    path=case/"trials.tsv"
    if not path.exists():
        return {}
    from premise_check import scope, categories
    out={}
    for node,key,cost,access,*tail in table(path.read_text(),TRIALS):
        require(node in tasks and ID.fullmatch(key) and key not in out, "UNKNOWN_OR_DUPLICATE_TRIAL")
        require(cost in COST and access in ACCESS,"UNRANKED_TRIAL")
        identity=scope(tail[:5])
        a,b,rival,yes,no=tail[5:]
        left,right=categories(a),categories(b)
        if not distinct(rival,claims[node]) or not distinct(yes,no):
            power="NO_DECISION_CHANGE"
        elif left==right:
            power="SAME"
        else:
            power="OVERLAP" if left & right else "DISJOINT"
        out[key]=(node,cost,access,identity,left,right,power,yes,no)
    return out


def observations(case, trials, *, counter_probes=None):
    source=case/"readings.tsv"
    if not source.exists():
        return {},set()
    from premise_check import categories, scope, distinguish
    later=(case/"later.md").read_text()
    inspected={}
    mixed=set()
    seen=set()
    verification=case.parent/"verification"
    require(not verification.is_symlink(),"REDIRECTED_VERIFICATION")
    for key,*tail in table(source.read_text(),READINGS):
        require(key in trials,"UNPLANNED_READING")
        _,_,access,identity,*_=trials[key]
        require(access=="ready","TRIAL_NOT_READY")
        observed,name,pin,anchor=tail[5:]
        require(observed=="unknown" or len(categories(observed))==1,"SINGLE_EVENT_ONLY")
        path=verification/name
        require(Path(name).name==name and not path.is_symlink() and path.is_file()
                and path.stat().st_size<=16*1024*1024,"MISSING_LOCAL_EVIDENCE")
        data=path.read_bytes()
        require(sha256(data).hexdigest()==pin and cited(anchor,data.decode())
                and cited(anchor,later),"UNBOUND_OBSERVATION")
        require((key,pin,anchor) not in seen,"DUPLICATE_READING")
        seen.add((key,pin,anchor))
        if scope(tail[:5])!=identity:
            mixed.add(key)
            inspected.setdefault(key,set())
        else:
            inspected.setdefault(key,set()).add(observed)
    # Wrong versions and unknown values cannot erase a matching counterexample.
    opposed=set()
    findings={}
    for key,values in inspected.items():
        node,_,_,_,left,right,*_=trials[key]
        known=values-{"unknown"}
        if known-left or len(known)>1:
            opposed.add(node)
            if counter_probes is not None and known-left:
                counter_probes.setdefault(node, set()).add(key)
        findings[key]=("SCOPE_MISMATCH" if key in mixed else
                       distinguish(left,right,values,tested=True)[1])
    return findings,opposed


def review(folder, stage, *, roots=None, case=None, counter_probes=None):
    """Build the same table at recording and replay, blind to later stages."""
    case=case or folder/"case"
    nodes,parents,impact,claims=graph(case)
    task_path=case/"tasks.tsv"
    tasks={}
    if task_path.exists():
        for key,priority,_,_,expected,opposite,decision in table(task_path.read_text(),TASKS):
            require(priority in {"P0","P1","P2"} and key not in tasks,"INVALID_REVIEW_TASK")
            tasks[key]=(priority,expected,opposite,decision)
        require(set(tasks)=={k for k,(t,_) in nodes.items() if t in {"risk","link","check"}},
                "TASK_COVERAGE_MISMATCH")
    trials=plans(case,tasks,claims)
    found,opposed=({},set()) if stage=="first" else observations(
        case,trials,counter_probes=counter_probes)
    if roots is not None:
        roots.update(opposed)
    updates={} if stage!="update" else {k:a for k,a,_,_ in table((case/"update.tsv").read_text(),UPDATE)}
    # Two different tests of the same claim cannot both choose a winner
    # when the supported directions differ, even if each row is clean.
    for node in tasks:
        keys=[k for k in found if trials[k][0]==node and trials[k][6] in {"OVERLAP","DISJOINT"}]
        directions={found[k] for k in keys}
        if ({"CHALLENGE_PREMISE","CHALLENGE_RIVAL"}<=directions or
                "CONFLICTING_OBSERVATIONS" in directions or "REOPEN_BOTH" in directions and len(keys)>1):
            for k in keys:
                found[k]="CONFLICTING_OBSERVATIONS"
        if updates and node in opposed:
            require(all(updates.get(k)!="keep" for k in nodes if k==node or node in parents[k]),
                    "UNREVIEWED_COUNTEREXAMPLE "+node)
    orders={}
    def rank(key):
        node,cost,_,_,_,_,power,_,_=trials[key]
        return (tasks[node][0],not impact[node],power!="DISJOINT",COST.index(cost),-impact[node],key)
    chosen=[]
    for key in sorted(trials,key=rank):
        node,_,access,_,_,_,power,_,_=trials[key]
        if power in {"SAME","NO_DECISION_CHANGE"}:
            order="STOP"
        elif access!="ready":
            order="HOLD"
        elif any(node==n for n in chosen):
            order="ALTERNATIVE"
        elif any(node in parents[n] or n in parents[node] for n in chosen):
            order="DEPENDENT"
        else:
            order="PARALLEL" if chosen else "FIRST_REVIEW"
            chosen.append(node)
        orders[key]=order

    rows=[REPORT]
    ordered=list(sorted(trials,key=rank))
    covered={v[0] for v in trials.values()}
    for key in ordered:
        node,cost,access,_,_,_,power,yes,no=trials[key]
        order=orders[key]
        finding=found.get(key,"PENDING")
        purpose=tasks[node][-1]
        if finding=="REOPEN_BOTH":
            action="REOPEN_BOTH"
        elif finding in {"CONFLICTING_OBSERVATIONS","SCOPE_MISMATCH","OBSERVATION_PENDING"}:
            action="HOLD_AND_REOPEN" if node in opposed else "HOLD_EVIDENCE"
        elif order=="STOP" and node in opposed:
            action="REOPEN_PREMISE"
        elif order=="STOP":
            action="STOP_LOW_VALUE"
        elif order=="HOLD":
            action="HOLD_"+access.upper()
        elif finding=="PENDING":
            action=order if stage=="first" else "WAIT_EVIDENCE"
        elif finding=="CHALLENGE_PREMISE":
            action,purpose="SWITCH_REVIEW",no
        elif finding=="CHALLENGE_RIVAL":
            action,purpose="CONTINUE_REVIEW",yes
        elif finding=="BOTH_COMPATIBLE":
            action="SWITCH_METHOD"
        else:
            action="HOLD_EVIDENCE"
        decision=updates.get(node,"-")
        rows.append("\t".join((node,key,tasks[node][0],str(impact[node]),power,cost,access,
                              order,finding,action,purpose,decision,"NO_TRANSFER")))
    for key,(kind,_) in nodes.items():
        if kind not in {"risk","link","check"} or key in covered:
            continue
        priority,pos,neg,decision=tasks.get(key,("-","","",claims[key]))
        if key not in tasks:
            action="CORE_REVIEW"
        elif not distinct(pos,neg):
            action="STOP_SAME_PREDICTION"
        else:
            action="COMPARE_BEFORE_TEST"
        rows.append("\t".join((key,"-",priority,str(impact[key]),"UNRANKED","-","-","-",
                              "UNASSESSED",action,decision,updates.get(key,"-"),"NO_TRANSFER")))
    return "\n".join(rows)+"\n"

# --- P1-1 (plan line 35): one action vocabulary and the revision input ---

REVISION = ("issue	node	change	earliest_premise	counterexample	affected	"
            "unchanged_keep_reason	action	why	criteria_version")
PROPOSED = ("issue	action	actor_role	earliest_premise	counterexample	"
            "evidence_required	summary	note")
CRITERIA_VERSION = "P1-1/2026-12-19"
ISSUES = ("id	title	level	task	returnTo	owner	cause	impact	before	"
          "blocker	next	accept")

# The canonical action vocabulary. Three vocabularies existed before this:
# the review actions, the premise comparison results and the trace actions.
# They are now one table, so a decision, a premise and a trace row can be
# compared without a translation that loses the meaning.
ACTION_SEMANTICS = {
    "SWITCH_METHOD": ("REVIEW", "换一种能分辨的验证方法", True),
    "REOPEN_PREMISE": ("CHANGE", "重开被推翻的前提", True),
    "REOPEN_BOTH": ("CHANGE", "重开两种解释", True),
    "HOLD_AND_REOPEN": ("CHANGE", "保留证据缺口并重开", True),
    "SWITCH_REVIEW": ("CHANGE", "沿相反预期继续复核", True),
    "CONTINUE_REVIEW": ("REVIEW", "沿原预期继续复核", True),
    "REVIEW_DEPENDENCY": ("REVIEW", "重查受影响的前提和依赖项", True),
    "HOLD_EVIDENCE": ("HOLD", "等待可核证据", True),
    "WAIT_EVIDENCE": ("HOLD", "等待本轮观测", True),
    "HOLD_PERMISSION": ("HOLD", "缺授权", False),
    "HOLD_NEEDS_INPUT": ("HOLD", "缺输入", False),
    "HOLD_CONFLICT": ("HOLD", "资料冲突", True),
    "STOP_LOW_VALUE": ("STOP", "该分支不能改变取舍", False),
    "STOP_SAME_PREDICTION": ("STOP", "两种解释给同一预期", False),
    "CORE_REVIEW": ("REVIEW", "核心节点待复核", True),
    "COMPARE_BEFORE_TEST": ("REVIEW", "先比较解释再试验", False),
    "UNCHANGED": ("KEEP", "本项无关，保留原状", False),
}
# The premise comparison results and the trace actions map onto it.
FINDING_SEMANTICS = {
    "CHALLENGE_PREMISE": "REOPEN_PREMISE",
    "CHALLENGE_RIVAL": "CONTINUE_REVIEW",
    "BOTH_COMPATIBLE": "SWITCH_METHOD",
    "REOPEN_BOTH": "REOPEN_BOTH",
    "CONFLICTING_OBSERVATIONS": "HOLD_AND_REOPEN",
    "SCOPE_MISMATCH": "HOLD_EVIDENCE",
    "OBSERVATION_PENDING": "WAIT_EVIDENCE",
    "PENDING": "WAIT_EVIDENCE",
    "UNASSESSED": "CORE_REVIEW",
}
TRACE_ACTIONS = {
    "keep": "HOLD_EVIDENCE",
    "verify": "HOLD_EVIDENCE",
    "change": "REOPEN_PREMISE",
    "drop": "STOP_LOW_VALUE",
    "open": "WAIT_EVIDENCE",
}
for _order in ("FIRST_REVIEW", "PARALLEL", "DEPENDENT", "ALTERNATIVE"):
    ACTION_SEMANTICS[_order] = ("REVIEW", "首稿的建议核查顺序", False)
CHANGE_ACTIONS = {k for k, (family, _, _) in ACTION_SEMANTICS.items() if family == "CHANGE"}


def canonical_action(name):
    """One name for one meaning. An unknown word is reported, not guessed."""
    name = str(name or "")
    if name in ACTION_SEMANTICS:
        return name
    if name in FINDING_SEMANTICS:
        return FINDING_SEMANTICS[name]
    if name in TRACE_ACTIONS:
        return TRACE_ACTIONS[name]
    return "UNKNOWN_ACTION"


def issue_map(records, node_text=None):
    """Only a unique recorded ID or an exact, unambiguous phrase can link an issue."""
    if records is None:
        return {}
    from review_cycle import table as issue_table
    issues = issue_table(Path(records) / "issues.tsv", ISSUES, empty=True)
    tokens = {}
    for code, row in issues.items():
        for term in [code, row["title"], *row["impact"].split(",")]:
            term = term.strip().casefold()
            if term and term != "-":
                tokens.setdefault(term, set()).add(code)
    out = {}
    for node, text in (node_text or {}).items():
        # IDs take priority, including an unknown ID. ER-1 cannot match ER-10.
        codes = set(re.findall(r"(?<![a-zA-Z0-9_.-])ER-[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*", text))
        if not codes:
            codes = set().union(*(tokens.get(s.strip().casefold(), set()) for s in text.splitlines()))
        if len(codes) == 1 and codes <= issues.keys():
            out[node] = next(iter(codes))
    return out


def _revision_trace(folder, case, stage, opposed):
    """Recheck prior stage seals for WF runs. Raw draft inputs still use trace rules."""
    from research_trace import STAGES, decisions, impacts, objections
    require(stage in STAGES, "BAD_STAGE")
    if ((folder / "start.sha256").exists() or any(folder.glob("*.pin"))
            or any((case / (s + ".sha256")).exists() for s in STAGES)):
        import engineering_workflow as wf
        require(case == folder / "case", "CASE_MISMATCH")
        for current in STAGES:
            pin = folder / (current + ".pin")
            require(pin.is_file() and not pin.is_symlink(), "MISSING_STAGE_PIN "+current)
            manifest = case / (current + ".sha256")
            require(not manifest.is_symlink(), "REDIRECTED_MANIFEST "+current)
            if (case / "tasks.tsv").exists():
                require(any(line.endswith("  tasks.tsv") for line in manifest.read_text().splitlines()),
                        "LATE_DECISION_FILE tasks.tsv")
            projected = wf.audit(folder, current, pin.read_text().strip(), False)
            wf.verify_decisions(folder, current)
            if current == stage:
                return [line.split("\t") for line in projected.splitlines()[1:]]
    main = (case / "main.md").read_text()
    nodes = initial((case / "first.tsv").read_text(), main)
    targets, actions = set(), {}
    if stage != "first":
        later = (case / "later.md").read_text()
        targets = objections((case / "challenge.tsv").read_text(), "main", nodes, later) | opposed
        if stage == "update":
            actions = decisions((case / "update.tsv").read_text(), nodes, main, later)
    trace = impacts(nodes, targets, actions)
    require(not any(r[-1] == "STALE_KEEP" for r in trace), "STALE_KEEP")
    return trace


def revision_inputs(folder, stage="impact", *, case=None, records=None):
    """One row per original node. A need to recheck is not proof a part must change."""
    import research_trace as trace
    require(stage in trace.STAGES, "BAD_STAGE")
    folder = Path(folder)
    case = case or folder / "case"
    counters, opposed = {}, set()
    report = review(folder, stage, case=case, roots=opposed, counter_probes=counters)
    nodes, parents, _, claims = graph(case)
    probes = {node: [] for node in nodes}
    for item in report.splitlines()[1:]:
        row = dict(zip(REPORT.split("\t"), item.split("\t")))
        probes[row["node"]].append(row)
    audit = _revision_trace(folder, case, stage, opposed)
    roots = {node: set(ids.split(",")) - {"-"} for node, _, _, ids, _, _ in audit}
    challenges = {}
    if stage != "first":
        for arm, node, anchor, objection in table((case / "challenge.tsv").read_text(), trace.CHALLENGE):
            if arm == "main":
                challenges.setdefault(node, []).append(f"质疑 [{anchor}] {objection}")
    updates = {node: (action, reason) for node, action, _, reason in
               table((case / "update.tsv").read_text(), UPDATE)} if stage == "update" else {}
    revisions = set(counters) | {k for k,(action,_) in updates.items() if action in {"change","drop"}}
    raw = (case / "first.tsv").read_text()
    text = {r[0]: r[3] + "\n" + r[4] for r in table(raw, FIRST)}
    if stage != "first" and (case / "assessment.tsv").is_file():
        from assumption_audit import ASSESS
        for _, node, _, issue, *_ in table((case / "assessment.tsv").read_text(),
                                           "\t".join(ASSESS.split())):
            if node in nodes and issue != "-":
                text[node] += "\n" + issue
    mapping = issue_map(records, text)

    out = []
    for node in nodes:
        results = probes[node]
        changed = node in revisions
        upstream = [k for k in nodes if k != node and k in roots[node]]
        descendants = [k for k in nodes if node in parents[k]]
        affected = descendants if roots[node] else []
        downstream = [k for k in descendants if k in roots[k]]
        earliest = next((k for k in nodes if k in parents[node] and k in revisions), node)
        # Individual probes can support the premise, oppose it, or require more
        # input. Retain all three, but name only contrary probes in the evidence.
        counter = counters.get(node, set())
        reasons = [f"first.tsv#{node} {claims[node]}"]
        reasons.extend(f"{r['probe']} {r['next']} {r['finding']} {r['purpose']}" for r in results)
        reasons.extend(challenges.get(node, ()))
        decision, explanation = updates.get(node, ("-", ""))
        if decision != "-":
            reasons.append(f"处置 {decision} {explanation}")
        if counter:
            actions = {r["next"] for r in results if r["probe"] in counter}
            action = next((s for s in ("HOLD_AND_REOPEN", "REOPEN_BOTH", "REOPEN_PREMISE",
                                        "SWITCH_REVIEW") if s in actions), "REOPEN_PREMISE")
        elif decision in {"change", "open", "drop"}:
            action = canonical_action(decision)
        elif roots[node]:
            action = "REVIEW_DEPENDENCY"
        elif results:
            action = canonical_action(next((r["next"] for r in results if
                r["next"].startswith(("HOLD_", "WAIT_"))), results[0]["next"]))
        else:
            action = "UNCHANGED"
        if node in roots[node] and not changed:
            reasons.append("本项需复核，质疑或缺证不等于已推翻原件")
        if changed:
            keep = "-"
        elif upstream:
            keep = "UNCHANGED_DOWNSTREAM 随上游 " + ",".join(upstream) + " 复核"
        elif node in roots[node]:
            keep = "UNCHANGED_PENDING 本项待复核"
        elif downstream:
            keep = "UNCHANGED_UPSTREAM 下游 " + ",".join(downstream) + " 需复核，本项暂不改"
        else:
            keep = "UNCHANGED_NO_COUNTEREXAMPLE 本节点无反例"
        out.append({"issue": mapping.get(node, "-"), "node": node,
                    "change": "YES" if changed else "NO",
                    "earliest_premise": earliest if changed else "-",
                    "counterexample": ",".join(sorted(counter)) or "-",
                    "affected": ",".join(affected) or "-",
                    "unchanged_keep_reason": keep, "action": action,
                    "why": " / ".join(reasons),
                    "criteria_version": CRITERIA_VERSION})
    return out


def revision_table(rows):
    """One rebuildable table. It never writes a sealed ledger."""
    names = REVISION.split("\t")
    body = "\t".join(names) + "\n"
    for row in rows:
        body += "\t".join(str(row.get(name, "-")).replace("\t", " ").replace("\n", " ")
                           for name in names) + "\n"
    return body


def proposed_events(rows):
    """Draft review events for the main line to register by hand.

    The tool never invents an event. It states which issue would be reopened,
    which action is meant and which evidence still has to be cited. Only a
    person with the originals can register the real event.
    """
    out = []
    for row in rows:
        if row["change"] != "YES" or row["issue"] == "-" or row["counterexample"] == "-":
            continue
        out.append({"issue": row["issue"], "action": "REOPEN_OR_RETURN",
                    "actor_role": "reviewer", "earliest_premise": row["earliest_premise"],
                    "counterexample": row["counterexample"],
                    "evidence_required": "case/readings.tsv " + row["counterexample"] + " 及对应原件",
                    "summary": f"{row['node']} 及其下游 {row['affected']} / {row['why']}",
                    "note": "仅为提案。主线先核是否已有同版处置，再按权限核对原件、版本与影响范围。"})
    names = PROPOSED.split("\t")
    body = "\t".join(names) + "\n"
    for row in out:
        body += "\t".join(str(row.get(name, "-")).replace("\t", " ").replace("\n", " ")
                           for name in names) + "\n"
    return body, out
