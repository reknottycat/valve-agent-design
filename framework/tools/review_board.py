"""Assemble a local, read-only technical review. Never execute case data or contact providers."""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_cycle as rc

ASSETS = Path(__file__).resolve().parents[1] / "review"
ZONE = timezone(timedelta(hours=8))
SOURCES = "id label path sha256"
CONFIG = "id product revision title headline next warning focus links history control workflow"
HISTORY = "id task when actor revision status evidence summary"
TASK_PROOF = "task event revision input execution artifact review executor reviewer verdict basis summary"
TASK_REQUIREMENTS = ("id", "title", "work", "inputs", "outputs", "accept", "depends")


def task_requirements_digest(project_id, project_revision, task):
    """Bind review claims to the current project context and required task fields."""
    record = [("project_id", project_id), ("project_revision", project_revision)]
    record.extend((field, task[field]) for field in TASK_REQUIREMENTS)
    payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_proof_record(text, label, expected):
    """Accept exactly one complete, unambiguous key/value record."""
    parsed = {}
    for line in text.splitlines():
        if not line or " " not in line:
            raise ValueError(label + " malformed line")
        key, value = line.split(" ", 1)
        if not key or not value or key in parsed or key not in expected:
            raise ValueError(label + " duplicate, empty, or unrelated field " + key)
        parsed[key] = value
    if set(parsed) != set(expected) or parsed != expected:
        raise ValueError(label + " incomplete or mismatched fields")
    return parsed


AUDITS = "id issue revision when report receipt evidence"
DISPLAY = ("id reader origin purpose premise expected counter effect minimum joint "
           "match coverage finding binding event asof probe evidence reopen unaffected decision").split()


def condition_history(folder, issues, files, links, now, alerts, *, events=()):
    """Read pinned WF reports. Do not let a new review close or overwrite an ER event."""
    index=folder/"assumption-audits.tsv"
    if not index.exists():
        return
    from assumption_audit import REPORT
    by_id={q["id"]:q for q in issues}
    audits=rc.table(index,AUDITS)
    latest={}
    by_condition={}
    for audit in audits.values():
        k=audit["issue"]
        rc.require(k in by_id, "unknown review issue "+k)
        issue=by_id[k]
        at=rc.parse_time(audit["when"])
        rc.require(latest.get(k,at)<=at<=now and at!=latest.get(k), "review date "+k)
        latest[k]=at
        report,receipt=audit["report"],audit["receipt"]
        refs=[report,receipt,*rc.ids(audit["evidence"])]
        rc.require(all(i in links for i in refs) and len(set(refs))==len(refs), "bad review link "+k)
        audit_view=dict(revision=audit["revision"],when=at.astimezone(ZONE).strftime("%Y-%m-%d %H:%M"),
                        links=[links[i] for i in refs],claims=[])
        problem=""
        if not all(i in files for i in refs):
            problem="核查原件缺失或变更"
        else:
            summary=files[receipt].read_text()
            stamp=rc.digest(files[report])
            if (not re.search(r"(?m)^ASSUMPTIONS update (?:SELF_REVIEW|DECLARED_READER) REOPEN [^ \n]+ "
                              r"SHA256 "+stamp+r" .+ NO_TRANSFER$",summary)
                    or not re.search(r"(?m)^FORMAL_REVIEW_ONLY\b",summary)
                    or "ASSUMPTION_AUDIT BLOCKED" in summary):
                problem="缺与本表相符的汇合回执"
            else:
                for p in rc.table(files[report],REPORT).values():
                    if p["issue"]!=k:
                        continue
                    rc.require(p["boundary"]=="NO_TRANSFER","review boundary violated")
                    claim={key:p[key] for key in DISPLAY}
                    by_condition.setdefault(k,{})[p["id"],p["purpose"]]=(claim,at,audit["revision"],report)
                    audit_view["claims"].append(claim)
                if not audit_view["claims"]:
                    problem="核查表未引用此问题号"
        audit_view["problem"]=problem
        issue.setdefault("audits",[]).append(audit_view)
        if problem:
            alerts.append(k+" · "+problem)
    for k in latest:
        issue=by_id[k]
        active=issue["audits"][-1]
        current=issue["history"][-1]["revision"]
        outstanding=[]
        for claim,at,rev,report in by_condition.get(k,{}).values():
            # rc.replay already enforces REOPEN after a prior CLOSE, distinct
            # authors/reviewer/approver and a fresh, same-revision submission.
            cleared=(claim["finding"] in {"SUPPORTED","OUTSIDE"} and rev==current and
                     any(e["issue"]==k and e["action"]=="ACCEPT" and e["revision"]==current
                         and rc.parse_time(e["when"])>at and report in rc.ids(e["evidence"])
                         for e in events))
            if not cleared:
                outstanding.append(claim["id"])
        if not active["problem"]:
            if any(a["problem"] for a in issue["audits"]):
                active["problem"]="此前审计的证据链不完整"
            elif active["revision"]!=current:
                active["problem"]="构型已变，须按本版重查"
            elif issue["status"]=="通过" and outstanding:
                active["problem"]="原问题已关闭，以下前提缺同版复审，请按原号重开 · "+"、".join(outstanding)
            if active["problem"]:
                alerts.append(k+" · "+active["problem"])
        if active["problem"]:
            issue["status"]="受阻"
            issue["blocker"]=active["problem"]+"。原记录 "+issue["blocker"]


local = rc.local_source


def inspect_sources(workspace, records, entry):
    files, links, alerts = {}, {}, []
    for key, row in records.items():
        item = row["path"]
        if item.startswith("codex:"):
            rc.require(re.fullmatch(r"codex://threads/[0-9a-f-]{36}", item) and row["sha256"] == "-", "invalid chat")
            links[key] = {"label": row["label"], "state": "待核", "href": item}
            continue
        f = local(workspace, item)
        rc.require(re.fullmatch(r"[0-9a-f]{64}", row["sha256"]), "hash missing " + key)
        try:
            ok = "有效" if rc.digest(f) == row["sha256"] else "已变更"
        except OSError:
            ok = "缺失"
        if ok != "有效":
            alerts.append(f"{row['label']} · {ok}，核原件再判断")
        # Bind only known evidence. Missing and replaced paths do not become clickable.
        href = quote(os.path.relpath(f, start=entry.parent), safe="/") if ok == "有效" else ""
        links[key] = {"label": row["label"], "state": ok, "href": href}
        if ok == "有效":
            files[key] = f
    return files, links, alerts


def coverage(folder, on):
    return [(row, *rc.standard(row, on=on))
            for row in rc.table(folder/"standards.tsv", rc.NORMS).values()]


def attempts_of(work, workspace, now):
    """Keep the last state of each attempt. History alone never proves a current return."""
    if work is None:
        return {}, [], [], {}
    import next_action as na
    work = Path(work).resolve()
    path = work / "action-receipts.tsv"
    history = work / "action-history.tsv"
    try:
        rc.require(not path.is_symlink() and not history.is_symlink(), "redirected receipt view")
        receipts = na.read_receipts(path)
        legacy = not history.is_file()
        if legacy:
            rows = list(receipts.values())
        else:
            rows, latest = na.snapshots(history, work, check_artifacts=False)
            rc.require(latest == receipts, "history mismatch")
        attempts = {(row["key"], row["attempt"]): row for row in rows}
        actions = work / "next-actions.tsv"
        states = work / "next-actions-state.tsv"
        current = {}
        if actions.exists() or states.exists():
            rc.require(not actions.is_symlink() and not states.is_symlink(), "redirected plan")
            plans = na.read_rows(actions, na.ACTIONS)
            view = na.read_rows(states, "key issue state dispatch flags owner".split())
            rc.require(len(plans) == len(view), "plan size mismatch")
            for state, plan in zip(view, plans):
                rc.require(state["issue"] == plan["issue"] and state["owner"] == plan["owner"]
                           and state["key"] not in current, "plan identity mismatch")
                current[state["key"]] = dict(plan, _flags=state["flags"], _state=state["state"],
                                             _dispatch=state["dispatch"])
        grouped = {}
        for (key, attempt), row in attempts.items():
            rc.require(int(attempt) >= 1 and rc.parse_time(row["when"]) <= now, "attempt/date")
            plan = current.get(key)
            matched = (not legacy and plan and receipts.get(key) == row and plan["input_sha"] != "-"
                       and row["input_sha"] == plan["input_sha"] and row["owner"] == plan["owner"])
            item = dict(row, check="历史记录")
            if matched:
                item["check"] = "已对照当前任务"
            if row["state"] in ("DISPATCHED","RETURNED") and matched:
                try:
                    def within(path):
                        resolved = path.resolve()
                        rc.require(path.is_absolute() and not path.is_symlink() and
                                   (workspace in resolved.parents or work in resolved.parents),
                                   "outside receipt scope")
                    files = [Path(row[k].rpartition("#")[0]) for k in ("dispatch","receipt")]
                    for source in files:
                        within(source)
                    refs = na.evidence_refs(*files, key, attempt)
                    rc.require(refs == [row["dispatch"], row["receipt"]], "receipt drift")
                    if row["state"] == "RETURNED":
                        target = Path(row["artifact"])
                        within(target)
                        rc.require(target.is_file() and target.stat().st_size > 0 and
                                   row["exit_code"] == "0" and rc.digest(target) == row["artifact_sha"],
                                   "artifact drift")
                        item["check"] = "已核对交回文件"
                except (OSError, ValueError, RuntimeError):
                    item["check"] = "文件或凭据待核"
            for code in na.key_issues(key):
                linked = dict(item)
                if matched and code in rc.ids(plan["issue"]):
                    linked["_events"] = rc.ids(plan["source_event"])
                grouped.setdefault(code, []).append(linked)
        for items in grouped.values():
            items.sort(key=lambda t: (rc.parse_time(t["when"]), int(t["attempt"])))
        return grouped, [], rows, current
    except (OSError,ValueError,csv.Error,RuntimeError) as exc:
        return {}, ["LEDGER_UNREADABLE " + str(exc)[:100]], [], {}


SIDE_ACTION = {
    "SIDE_REQUIRED": "暂停原路重试，补做独立查证",
    "SIDE_WAIT": "暂停原路重试，待主线裁决",
    "SIDE_BLOCKED": "暂停原路重试，先恢复查证条件",
    "SIDE_STOP": "停止原路重试，待新的判别依据",
    "SIDE_READY": "按新方法复查原反例，领取前重核派工条件",
}


def side_views(plans, rows, issues, events, sources, steps):
    """Match a saved hint to the current ER inputs. It can never authorize a retry."""
    import failure_review
    import next_action as na
    from engineering_workflow import CRITERIA
    repeated = {k for k in issues if len(failure_review.streak(k, rows, events)) >= failure_review.LIMIT}
    marked = {k for p in plans.values() if "SIDE_" in p["_flags"] for k in rc.ids(p["issue"])}
    hints = dict.fromkeys(repeated | marked)
    identities = {(p["decision"], p["input_sha"]) for p in plans.values()}
    if len(identities) != 1:
        return hints
    decision, version = identities.pop()
    if not all(re.fullmatch("[a-f0-9]{64}", v) for v in (decision, version)):
        return hints
    if not repeated:
        return hints
    pins = {k: r["sha256"] for k, r in sources.items()}
    states = {s["issue"]: dict(s, basis=na.review_basis(issues[s["issue"]], events, pins))
              for s in steps}
    outcome = {"decision":decision, "input_sha":version, "criteria":CRITERIA, "issues":states}
    for expected in na.plan_next(outcome, issues):
        key = expected["_key"]
        plan = plans.get(key)
        if not plan or any(plan[k] != expected[k] for k in ("issue", "source_event", "owner", "accept_ref")):
            continue
        tags = [t for t in plan["_flags"].split(",") if t.startswith("SIDE_")]
        codes = set(na.key_issues(key))
        if len(tags) != 1 or tags[0] not in SIDE_ACTION or not repeated.intersection(codes):
            continue
        flag = tags[0]
        if flag != "SIDE_READY" and (plan["_state"] != flag or plan["_dispatch"] != "NO"):
            continue
        if flag == "SIDE_READY" and plan["_state"] != expected["_state"]:
            continue
        if any(r["key"] == key and r["input_sha"] != version for r in rows):
            continue
        for code in codes:
            hints[code] = (flag, plan["action"].partition("。原任务 ")[0])
    return hints


def show_side(issue, hint, alerts):
    step = issue["nextStep"]
    if step["state"] not in {"REDESIGN", "OPEN"}:
        return
    if hint is None:
        flag, action = "SIDE_BLOCKED", "缺同版失败处置记录，先用 next 重核本版处置及主线裁决"
        alerts.append(issue["id"] + " · " + action)
    else:
        flag, action = hint
    step["dispatch"] = "NO"
    step["flags"] = ",".join([*rc.ids(step["flags"]), flag])
    step["action"] = SIDE_ACTION[flag] + "。" + ("派工记录显示，" if hint else "") + action
    if flag != "SIDE_READY":
        step["state"] = "BLOCKED"
    step["resume_if"] = "核查同一决策的失败记录、方法变化及主线裁决。领取前须重新核对。"
    issue["resumeEvidence"] = step["resume_if"]


def show_attempts(issue, attempts, problems, alerts):
    step = issue["nextStep"]
    resume = step["resume_if"]
    for item in attempts:
        current = (step["event"] in item.pop("_events", []) and step["state"] in {"REDESIGN", "OPEN"}
                   and step["owner"] in (item["owner"], "-"))
        if not current:
            item["check"] = "历史记录，未与当前事件匹配"
        if not current and item["state"] in ("CLAIMED", "DISPATCHED"):
            alerts.append(issue["id"] + " · 旧任务仍在途，核对后再派")
            step["dispatch"] = "NO"
        if not current:
            continue
        step["dispatch"] = "NO"  # resume the existing action instead of making a duplicate
        if item["check"] == "已核对交回文件":
            resume = "已交回文件 " + item["artifact"] + "，需另行复审"
            step.update(state="WAIT_REVIEW", owner="-", action="核对交回物与原反例，交独立复核")
        elif item["check"] == "文件或凭据待核":
            alerts.append(issue["id"] + " · " + item["check"])
            resume = "先核实交回文件、凭据和退出码"
            step.update(state="BLOCKED", action=resume)
        elif item["state"] == "REVISION_REQUIRED":
            step.update(action="回件需修订，按原动作号重开复查")
            resume = item["reason"]
        elif item["state"] in ("FAILED", "ABANDONED"):
            resume += "。先核上一尝试的停点与恢复依据"
        else:
            resume += "。已有领取或派工记录，先查原执行进度"
            step.update(action="核对原执行进度，避免重复派工")
    if problems:
        step["dispatch"] = "NO"
        resume += "。先核实派工台账"
        if step["state"] in {"REDESIGN", "OPEN"}:
            step.update(state="BLOCKED", action="核实派工台账后再判断")
    if issue["status"] == "受阻" and step["state"] != "BLOCKED":
        step.update(state="BLOCKED", dispatch="NO", action="按原问题号复核阻断条件")
    issue.update(attempts=attempts, resumeEvidence=resume)


def lessons_of(folder,workspace):
    """Failures of the review chain as lesson candidates. Read-only."""
    try:
        import engineering_lessons as el
    except ImportError as exc:
        return [],["LESSONS_UNAVAILABLE "+str(exc)[:60]]
    try:
        rows,problems=el.harvest_from_records(folder,workspace)
    except (OSError,ValueError,KeyError,csv.Error) as exc:
        return [],["LESSONS_BLOCKED "+str(exc)[:60]]
    return rows,problems


def assemble(workspace, folder, entry, now, work=None):
    """Maps one existing review log to a browser data projection. Never marks an issue closed by inference."""
    (c,) = rc.table(folder/"overview.tsv", CONFIG).values()
    sources = rc.table(folder/"sources.tsv", SOURCES)
    files, links, alerts = inspect_sources(workspace.resolve(), sources, entry)
    tasks = rc.table(folder/"tasks.tsv", rc.TASKS)
    issues = rc.table(folder/"issues.tsv", rc.ISSUES, empty=True)
    people = rc.table(folder/"people.tsv", rc.PEOPLE)
    rc.require(len({r["name"] for r in people.values()}) == len(people), "identity reused across roles")
    events = rc.table(folder/"events.tsv", rc.EVENTS, empty=True)
    rc.require(all(u["issue"] in issues for u in events.values()), "orphan event")
    rc.require(c["focus"] in tasks, "unknown focus")
    valid = {k: k in files for k in sources}
    candidates = rc.load_candidates(folder, issues)
    hard = rc.load_gates(folder)
    def linked(value):
        return [links[k] for k in rc.ids(value)]
    def fmt(timestamp):
        return rc.parse_time(timestamp).astimezone(ZONE).strftime("%Y-%m-%d %H:%M")
    def event_item(e, who, state):
        return {"when":fmt(e["when"]), "actor":who, "status":state,
                "summary": e["summary"], "revision": e["revision"], "links": linked(e["evidence"])}

    # The ledger and the actual recorded WF verdict have separate owners. Both must be current.
    if c["history"] not in files:
        alerts.append("项目台账缺失或已更新，当前为旧快照。核对增量后重新汇合。")
    else:
        ledger = files[c["history"]].read_text()
        if c["revision"] not in ledger or c["id"] not in ledger:
            alerts.append("项目台账未确认本次构型和审查批次")
    if c["workflow"] not in files:
        alerts.append("缺同版 WF 汇合回执，只保留上次研究记录")
    else:
        verdict = files[c["workflow"]].read_text()
        if not all("\n"+token in "\n"+verdict for token in ("UNRESOLVED ", "FORMAL_REVIEW_ONLY")):
            alerts.append("WF 汇合回执缺少处置范围，请查原文")
    count = 0
    if c["control"] not in files:
        alerts.append("冻结表无法读取，计数未知。保持禁止传值。")
        count = -1
    else:
        with files[c["control"]].open(encoding="utf-8-sig", newline="") as f:
            original = list(csv.DictReader(f, delimiter="\t"))
        rc.require(original and len({r["task"] for r in original})==len(original), "empty/duplicate control")
        count = sum(r["status"] == "HOLD" for r in original)
        if count != len(original) or any(r["transfer"]!="NO_TRANSFER" for r in original):
            alerts.append("冻结记录出现其他状态，请单独确认，不据此授权生产。")

    standards = coverage(folder, now.date())
    stale = [row["id"] for row, _, gaps in standards if "RECHECK_STATUS" in gaps]
    if stale:
        alerts.append("标准状态须在本次引用或交付前重新核对 · " + "、".join(stale))

    # One name for one thing. The count of candidate standards and the list of
    # lesson candidates are different values and never share a name.
    candidate_count = sum(row["use"] != "CONTEXT" for row, _, _ in standards)
    pending = sum(row["use"] != "CONTEXT" and bool(gaps) for row, _, gaps in standards)
    by_task = {k:[] for k in tasks}
    latest = {}
    for e in rc.table(folder/"task-history.tsv", HISTORY, empty=True).values():
        rc.require(e["status"] in rc.STATUS and rc.parse_time(e["when"])<=now, "task event")
        key = e["task"]
        rc.require(key in by_task and (key not in latest or rc.parse_time(latest[key]) < rc.parse_time(e["when"])),
                   "unknown or out-of-order task event " + key)
        latest[key] = e["when"]
        by_task[key].append(event_item(e, e["actor"], e["status"]))
    issue_view = []
    steps = []
    for k, r in issues.items():
        rc.require(r["task"] in tasks and r["returnTo"] in tasks, "unknown return route " + k)
        rc.require(r["level"] in {"P0","P1","P2"}, "priority " + k)
        log, step = rc.review_step(r, (e for e in events.values() if e["issue"] == k),
                                   people, tasks, sources, valid, candidates, hard, now,
                                   records=folder, workspace=workspace)
        history = [event_item(e, name, status) for e, name, status in log["history"]]
        row = dict(r, status=log["status"], after=log["after"], updated=history[-1]["when"],
                   links=linked(",".join(dict.fromkeys(x for e, _, _ in log["history"]
                                                      for x in rc.ids(e["evidence"])))),
                   history=history, impact="、".join(rc.ids(r["impact"])), nextStep=step)
        if step["state"] == "BLOCKED":
            row["status"] = "受阻"
            row["blocker"] = "待核 " + step["resume_if"] + "。原记录 " + row["blocker"]
            alerts.append(k + " · " + step["action"])
        row["evidenceStatus"] = log["origin"] or (
            "证据缺项，未完成核验" if log["gaps"] else
            "执行、复审与关闭来源已核，仅限该问题" if log["action"] == "CLOSE" else
            "执行、复审来源已核，待批准" if log["action"] == "ACCEPT" else
            "已交回，待独立核验" if log["action"] == "SUBMIT" else "未进入独立验收")
        issue_view.append(row)
        steps.append(step)

    condition_history(folder,issue_view,files,links,now,alerts,events=events.values())
    attempts, attempt_problems, rows, plans = attempts_of(work, workspace.resolve(), now)
    side = {}
    if work:
        try:
            side = side_views(plans, rows, issues, list(events.values()), sources, steps)
        except (ImportError, ValueError, TypeError) as exc:
            attempt_problems.append("SIDE_UNVERIFIED " + str(exc)[:100])
    lesson_candidates, lesson_problems = lessons_of(folder, workspace.resolve())
    alerts.extend(attempt_problems + lesson_problems)
    by_issue = {}
    for candidate in lesson_candidates:
        by_issue.setdefault(candidate["node"], []).append(candidate)
    for row in issue_view:
        show_attempts(row, attempts.get(row["id"], []), attempt_problems, alerts)
        if row["id"] in side:
            show_side(row, side[row["id"]], alerts)
        row["lessonCandidates"] = by_issue.get(row["id"], [])
    task_view = []
    task_events = rc.table(folder/"task-history.tsv", HISTORY, empty=True)
    proof_path = folder/"task-proof.tsv"
    proofs = {}
    proof_problem = ""
    if proof_path.exists():
        try:
            proofs = rc.table(proof_path, TASK_PROOF, key="task")
        except (OSError, ValueError, csv.Error) as exc:
            proof_problem = "任务通过证明表无效 · " + str(exc)[:100]
    people_by_id = people
    def task_proof_problem(task_id, task, task_events_for_id):
        if proof_problem:
            return proof_problem
        proof = proofs.get(task_id)
        if not proof:
            return "缺逐任务独立验收凭据"
        latest_event = task_events_for_id[-1] if task_events_for_id else None
        if not latest_event or proof["event"] != latest_event["id"]:
            return "证明未绑定最新任务历史事件"
        if latest_event["status"] != "通过" or latest_event["revision"] != proof["revision"]:
            return "末次历史事件状态或版本不符"
        if proof["verdict"] != "PASS":
            return "独立验收未明确通过"
        placeholder = {"-", "", "tbd", "todo", "pass", "fail", "unknown", "none", "n/a",
                      "通过", "待补", "占位", "未提供"}
        is_placeholder = lambda value: value.strip().lower() in placeholder
        if any(is_placeholder(proof[k]) for k in TASK_PROOF.split() if k != "verdict"):
            return "证明字段含空值或占位"
        if is_placeholder(proof["summary"]):
            return "缺原始验收条件摘要"
        # The acceptance statement must already exist in the task record. The proof
        # table cannot create a new condition and then cite itself as its authority.
        if is_placeholder(task["accept"]) or proof["summary"] != task["accept"]:
            return "摘要未绑定任务既有验收条件"
        if is_placeholder(task["inputs"]) or is_placeholder(task["outputs"]):
            return "任务输入或交付物为占位"
        declared_links = set(rc.ids(task["links"]))
        if proof["input"] not in declared_links or proof["basis"] not in declared_links:
            return "输入或原始验收依据未在任务原有链接中登记"
        refs = [proof[k] for k in ("input", "execution", "artifact", "review", "basis")]
        if any(ref == "-" or ref not in files for ref in refs):
            return "证明引用缺失或来源未通过摘要核验"
        if len(set(refs)) != len(refs):
            return "输入、执行、结果、复核和依据不得复用同一来源"
        digests = [rc.digest(files[ref]) for ref in refs]
        if any(files[ref].stat().st_size == 0 for ref in refs):
            return "证明来源为空文件"
        if any(files[ref].read_text(encoding="utf-8", errors="replace").strip() == "" for ref in refs):
            return "证明来源为空白"
        if len(set(digests)) != len(digests):
            return "输入、执行、结果、复核和依据内容重复"
        if not set(refs) <= set(rc.ids(latest_event["evidence"])):
            return "末次历史事件未引用完整证明"
        executor = people_by_id.get(proof["executor"])
        reviewer = people_by_id.get(proof["reviewer"])
        if not executor or not reviewer or executor["role"] != "engineer" or reviewer["role"] not in {"reviewer", "approver"}:
            return "执行者或复核者角色无效"
        if executor["name"] == reviewer["name"] or latest_event["actor"] != reviewer["name"]:
            return "执行与复核未独立，或末次事件并非复核者记录"
        basis = files[proof["basis"]].read_text(encoding="utf-8", errors="replace")
        if proof["summary"] not in basis:
            return "原始依据未包含任务验收条件"
        requirements_sha = task_requirements_digest(c["id"], c["revision"],
                                                    dict(task, id=task_id))
        execution = files[proof["execution"]].read_text(encoding="utf-8", errors="replace")
        expected_execution = {
            "TASK_PROOF_EXECUTION": "PASS", "TASK": task_id,
            "PROJECT": c["id"], "PROJECT_REVISION": c["revision"],
            "TASK_REQUIREMENTS_SHA": requirements_sha,
            "REVISION": proof["revision"], "INPUT": proof["input"],
            "INPUT_SHA": rc.digest(files[proof["input"]]),
            "ARTIFACT": proof["artifact"],
            "ARTIFACT_SHA": rc.digest(files[proof["artifact"]]),
            "EXECUTOR": proof["executor"]}
        review = files[proof["review"]].read_text(encoding="utf-8", errors="replace")
        expected_review = {
            "TASK_PROOF_REVIEW": "PASS", "TASK": task_id,
            "PROJECT": c["id"], "PROJECT_REVISION": c["revision"],
            "TASK_REQUIREMENTS_SHA": requirements_sha,
            "REVISION": proof["revision"], "EVENT": proof["event"],
            "INPUT": proof["input"], "INPUT_SHA": rc.digest(files[proof["input"]]),
            "EXECUTION": proof["execution"],
            "EXECUTION_SHA": rc.digest(files[proof["execution"]]),
            "ARTIFACT": proof["artifact"],
            "ARTIFACT_SHA": rc.digest(files[proof["artifact"]]),
            "BASIS": proof["basis"], "BASIS_SHA": rc.digest(files[proof["basis"]]),
            "REVIEWER": proof["reviewer"], "CRITERIA": proof["summary"]}
        try:
            parse_proof_record(execution, "执行记录", expected_execution)
        except ValueError:
            return "执行记录未唯一绑定项目、任务要求、本版输入与结果"
        try:
            parse_proof_record(review, "独立复核", expected_review)
        except ValueError:
            return "独立复核未唯一绑定项目、任务要求、最新事件及证据"
        try:
            from execution_evidence import origin_problem
        except ImportError:
            return "缺来源核验工具"
        return origin_problem(folder, workspace, "TASK", task_id)

    passed = set()
    seen = set()
    for k, r in tasks.items():
        parents = rc.ids(r["depends"])
        rc.require(set(parents) <= seen, "task order / dependency cycle " + k)
        seen.add(k)
        stamp = rc.parse_time(r["updated"])
        rc.require(stamp<=now and r["status"] in rc.STATUS, "task status/date " + k)
        affected = [i for i in issue_view if k in {i["task"],i["returnTo"]}]
        ts = by_task[k]
        rc.require(ts and (rc.parse_time(latest[k]) == stamp and
                   ts[-1]["status"] == r["status"]), "task ledger mismatch " + k)
        row = dict(r, depends=parents, updated=fmt(r["updated"]), history=ts, links=linked(r["links"]),
                   issues=[i["id"] for i in affected])
        missing = [r["label"] for r in row["links"] if r["state"] in ("缺失","已变更")]
        if missing or any(i["status"]=="受阻" for i in affected):
            declared_pass = row["status"] == "通过"
            prefix = "原记录申报通过，尚未核验。" if declared_pass else ""
            row.update(status="受阻",blocker=prefix + "相关证据须重核。" + row["blocker"])
        row["evidenceStatus"] = ("原件或关联问题受阻" if row["status"] == "受阻" else "未申报通过")
        if row["status"]=="通过":
            problem = task_proof_problem(k, r, [e for e in task_events.values() if e["task"] == k])
            if not problem and not set(parents) <= passed:
                problem = "前置任务未通过独立核验"
            row["evidenceStatus"] = problem or "执行与独立复核来源已核，仅限本项"
            if problem:
                row["status"] = "待审"
                row["blocker"] = "原记录申报通过，尚未核验。" + problem + "。不得据手填状态认定通过。"
                alerts.append(k + " · " + problem)
            elif not (ts and ts[-1]["links"] and all(u["state"]=="有效" for u in ts[-1]["links"]) and
                      all(i["status"]=="通过" for i in affected)):
                row["status"] = "待审"
                row["blocker"] = "关联问题或任务历史证据未通过核验。"
                alerts.append(k + " · 关联问题或任务历史证据未通过核验")
        if row["status"] == "通过":
            passed.add(k)
        task_view.append(row)
    return {**{k:c[k] for k in ("title","product","revision","headline","next","warning","focus")},
            "updated": now.strftime("%Y-%m-%d %H:%M"), "holdCount": count,
            "recorded": fmt(max(latest.values(),key=rc.parse_time)),
            "sourceCount": len(standards), "candidateCount": candidate_count,
            "pendingCount": pending,
            "links": linked(c["links"]), "alerts": alerts, "tasks":task_view, "issues":issue_view,
            "nextActions": steps, "lessonCandidates": lesson_candidates,
            "lessonProblems": lesson_problems+attempt_problems,
            "attemptCount": len({(item["key"],item["attempt"]) for row in issue_view
                                 for item in row["attempts"]})}


def write(report, out, template):
    marker = "__REVIEW_DATA__"
    html = template.read_text()
    rc.require(html.count(marker) == 1, "missing or duplicate data slot")
    raw = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",",":"))
    html = html.replace(marker, raw.replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026"))
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile("w",dir=out.parent,delete=False,encoding="utf-8") as f:
        f.write(html)
    os.replace(f.name, out)


def arguments(p):
    p.add_argument("records",type=Path)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--work",type=Path,help="Work directory that holds the action ledger")


def refresh(a):
    try:
        dest=a.output.absolute()
        root=a.workspace.resolve()
        rc.require(root in dest.resolve().parents and not dest.is_symlink() and dest.suffix==".html", "bad output")
        if dest.exists():
            rc.require(dest.is_file() and '<script type="application/json" id="board-data">' in dest.read_text(),
                       "refuse to replace another document")
        for item in rc.table(a.records/"sources.tsv", SOURCES).values():
            value = item["path"]
            if not value.startswith("codex:"):
                rc.require(local(root,value)!=dest.resolve(), "output collides with evidence")
        report=assemble(root,a.records,dest,datetime.now(ZONE),work=getattr(a,"work",None))
        write(report,dest,ASSETS/"workbench.html")
        print("READ_ONLY",len(report["tasks"]),"tasks",len(report["issues"]),"issues",
              report["holdCount"],"HOLD",len(report["alerts"]),"alerts",dest)
        print("OPEN_ISSUES",sum(q["status"]!="通过" for q in report["issues"]),
              "CANDIDATES_PENDING",report["pendingCount"],"NO_TRANSFER")
        print("LESSON_CANDIDATES",len(report["lessonCandidates"]),
              "ATTEMPTS",report["attemptCount"],"NO_TRANSFER")
        print("NEXT_ACTIONS",len(report["nextActions"]),
              "DISPATCHABLE",sum(1 for s in report["nextActions"] if s["dispatch"]=="YES"),
              "WAIT_ONLY",sum(1 for s in report["nextActions"] if s["dispatch"]=="NO"),
              "NO_TRANSFER")
        for msg in report["alerts"]:
            print("CHECK", msg)
        return 2 if report["alerts"] else 0
    except (OSError,ValueError,KeyError,csv.Error,TypeError,ImportError) as exc:
        print("BLOCKED",str(exc)[:210],"Previously generated page may be stale. NO_TRANSFER",file=sys.stderr)
        return 2


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    raise SystemExit(refresh(parser.parse_args()))
