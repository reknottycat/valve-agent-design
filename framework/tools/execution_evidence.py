"""WF-001 evidence origin. Read-only inspection never executes project tools.

The registrar controls /etc/wf-001, not the case author. Only explicit operator
commands run pre-registered, self-contained Python tools. Signing is a separate
operation on the signer's host; this module never reads a private key.
"""
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

import review_cycle as rc

ACTIVE = "id project kind subject plan_sha"
IDENTITY = "id name role public_key"
PLAN = ("id project project_revision kind subject revision requirements_sha input input_sha "
        "basis basis_sha decision action attempt dispatch_sha runner_sha verifier_sha checks executor reviewer approver")
RUN = ("id phase plan_sha tool_sha input_sha basis_sha artifact_sha started ended exit_code "
       "runtime stdout_sha stderr_sha prior_sha")
DECISION = "id phase plan_sha run_sha check_sha event record_sha actor prior_sha"
CONFIG = "id product revision title headline next warning focus links history control workflow"
SOURCES = "id label path sha256"
AUTHORITY = Path("/etc/wf-001")
require = rc.require
DIGEST = re.compile("[0-9a-f]{64}")
ID = re.compile("[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
ERRORS = (OSError, ValueError, KeyError, csv.Error, RuntimeError, subprocess.SubprocessError)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def one(path, fields):
    row, = rc.table(path, fields).values()
    return row


def encode(fields, row):
    values = [row[k] for k in fields.split()]
    require(all(x and x == x.strip() and not any(ord(c) < 32 for c in x) for x in values),
            "凭据有缺项或控制字符")
    return ("\t".join(fields.split()) + "\n" + "\t".join(values) + "\n").encode()


def create(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def policy(name, fields):
    # No project-local public keys, environment variables, alternate CLI roots
    # or network fallbacks. /etc is a symlink to /private/etc on macOS.
    root = AUTHORITY.parent.resolve(strict=True) / AUTHORITY.name
    path = root / name
    for obj in [*reversed(path.parents), path]:
        require(not obj.is_symlink() and obj.stat().st_uid == 0 and not obj.stat().st_mode & 0o022
                and not os.access(obj, os.W_OK), "站点授权表非独立只读")
    require(path.is_file(), "缺站点授权表")
    return rc.table(path, fields)


def source(workspace, sources, key):
    row = sources[key]
    path = rc.local_source(workspace, row["path"])
    require(path.is_file() and path.stat().st_size and rc.digest(path) == row["sha256"],
            "原件缺失或已变更 " + key)
    return path


def scope(records, kind, subject):
    project = one(records/"overview.tsv", CONFIG)
    tasks = rc.table(records/"tasks.tsv", rc.TASKS)
    if kind == "TASK":
        task = tasks[subject]
        require(task["accept"] != "-", "无验收条件")
        frozen = {k: task[k] for k in ("id", "title", "owner", "work", "inputs", "outputs",
                                       "recipient", "accept", "depends")}
        # Adding/removing a linked issue changes the scope of the task.
        issues = rc.table(records/"issues.tsv", rc.ISSUES, empty=True)
        frozen["issues"] = {k: v for k, v in issues.items()
                            if subject in (v["task"], v["returnTo"])}
    else:
        require(kind == "ER", "未知对象")
        frozen = rc.table(records/"issues.tsv", rc.ISSUES)[subject]
        require(frozen["accept"] != "-", "无问题关闭条件")
    return project, fingerprint(frozen)


def check_ids(raw):
    checks = rc.ids(raw)
    require(checks and all(ID.fullmatch(x) for x in checks), "缺少预登记必验项")
    return checks


def dispatch_context(plan, expected, artifact_sha=None):
    """Tie ER evidence to the original dispatch and the latest shared WF attempt."""
    if plan["decision"] == "DIRECT" and plan["kind"] == "TASK":
        require(plan["action"] == plan["subject"], "独立任务必须使用原任务号")
        return "DIRECT"
    import next_action as na
    require(plan["subject"] in na.key_issues(plan["action"]), "行动未涉及本对象")
    path = na.shared_history(Path(__file__).resolve().parents[2], plan["decision"])
    history, current = na.snapshots(path, None, check_artifacts=False)
    last = current.get(plan["action"])
    require(last and last["attempt"] == plan["attempt"] and last["state"] == expected,
            "无同一行动的有效派单，或尝试已退回、重开、失效")
    sent, = [r for r in history if r["key"] == plan["action"] and
             r["attempt"] == plan["attempt"] and r["state"] == "DISPATCHED"]
    refs = na.evidence_refs(*(sent[k].rsplit("#",1)[0] for k in ("dispatch","receipt")),
                            sent["key"], sent["attempt"])
    require(refs == [sent["dispatch"], sent["receipt"]] and DIGEST.fullmatch(sent["input_sha"]),
            "原始派单或接单凭据不符")
    if expected == "RETURNED":
        require(last["exit_code"] == "0" and last["artifact_sha"] == artifact_sha
                and na.file_digest(last["artifact"]) == artifact_sha
                and all(last[k] == sent[k] for k in ("receipt", "dispatch", "input_sha", "owner")),
                "非本次执行交回的原始产物")
    return fingerprint(sent)


def prepare(a):
    project, requirements = scope(a.records, a.kind, a.subject)
    sources = rc.table(a.records/"sources.tsv", SOURCES)
    for key in (a.input, a.basis):
        source(a.workspace, sources, key)
    check_ids(a.checks)
    row = dict(id=secrets.token_hex(16), project=project["id"], project_revision=project["revision"],
               kind=a.kind, subject=a.subject, revision=a.revision, requirements_sha=requirements,
               input=a.input, input_sha=sources[a.input]["sha256"], basis=a.basis,
               basis_sha=sources[a.basis]["sha256"], decision=a.decision, action=a.action,
               attempt=str(a.attempt), runner_sha=rc.digest(a.runner), verifier_sha=rc.digest(a.verifier),
               checks=a.checks, executor=a.executor, reviewer=a.reviewer, approver=a.approver)
    row["dispatch_sha"] = dispatch_context(row, "DISPATCHED")
    validate_plan(row)
    body = encode(PLAN, row)
    folder = a.records/"evidence"/row["id"]
    folder.mkdir(parents=True, exist_ok=False)
    create(folder/"plan.tsv", body)
    print("PLAN_ONLY", folder, sha(body), "AWAIT_REGISTRATION NO_TRANSFER")
    return row


def validate_plan(plan):
    require(all(ID.fullmatch(plan[k]) for k in ("id", "project", "kind", "subject", "input",
                "basis", "executor", "reviewer")), "对象编号无效")
    require(plan["kind"] in ("TASK", "ER") and re.fullmatch("[1-9][0-9]*", plan["attempt"])
            and not any(plan[k] == "-" for k in ("decision", "action", "revision", "project_revision")),
            "未绑定决策、行动、尝试和版本")
    require(plan["approver"] == "-" if plan["kind"] == "TASK" else ID.fullmatch(plan["approver"]),
            "问题关闭须指定独立批准人")
    require(plan["input_sha"] != plan["basis_sha"] and plan["runner_sha"] != plan["verifier_sha"],
            "输入与依据或执行与验证工具不能相同")
    check_ids(plan["checks"])


def active(records, workspace, kind, subject):
    project, requirements = scope(records, kind, subject)
    try:
        tickets = policy("active.tsv", ACTIVE)
        people = policy("people.tsv", IDENTITY)
    except FileNotFoundError as exc:
        raise ValueError("未配置独立授权来源，不能凭本地记录确认执行和复核") from exc
    current = [r for r in tickets.values() if (r["project"], r["kind"], r["subject"]) ==
               (project["id"], kind, subject)]
    require(len(current) == 1, "没有唯一的当前授权派单")
    ticket = current[0]
    folder = records/"evidence"/ticket["id"]
    require(not folder.is_symlink() and not folder.parent.is_symlink(), "凭据目录重定向")
    plan = one(folder/"plan.tsv", PLAN)
    validate_plan(plan)
    require(sha(encode(PLAN, plan)) == ticket["plan_sha"] == rc.digest(folder/"plan.tsv")
            and all(ticket[k] == plan[k] for k in ("id", "project", "kind", "subject")),
            "派单未获授权或有改动")
    require(plan["project_revision"] == project["revision"] and plan["requirements_sha"] == requirements,
            "项目版本或原始要求已变化，需重新派单")
    sources = rc.table(records/"sources.tsv", SOURCES)
    for key in ("input", "basis"):
        require(sources[plan[key]]["sha256"] == plan[key+"_sha"], "派单原件已变更")
        source(workspace, sources, plan[key])
    local = rc.table(records/"people.tsv", rc.PEOPLE)
    keys, names = set(), set()
    for role in ("executor", "reviewer", "approver"):
        code = plan[role]
        if code == "-":
            continue
        member = people[code]
        key = member["public_key"]
        require(re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}", key)
                and key not in keys and member["name"] not in names, "签署身份或公钥重复、无效")
        require(member["role"] == ("engineer" if role == "executor" else role)
                and all(local[code][k] == member[k] for k in ("role", "name")),
                "本地角色与授权身份不符")
        keys.add(key)
        names.add(member["name"])
    return folder, plan, people, sources


def verify_signature(folder, phase, member, data):
    sig = folder/(phase+".tsv.sig")
    require(sig.is_file() and not sig.is_symlink() and 0 < sig.stat().st_size < 8192,
            "缺独立签署凭据 " + phase)
    with tempfile.TemporaryDirectory() as d:
        allowed, detached = Path(d)/"allowed", Path(d)/"signed"
        allowed.write_text("wf001 " + member["public_key"] + "\n")
        detached.write_bytes(sig.read_bytes())
        check = subprocess.run(["/usr/bin/ssh-keygen", "-Y", "verify", "-f", str(allowed),
                                "-I", "wf001", "-n", "wf001-" + phase, "-s", str(detached)],
                               input=data, capture_output=True, timeout=10, env={"LC_ALL": "C"})
        require(check.returncode == 0, "独立签名核验失败 " + phase)


def report_path(folder, phase, ext="tsv"):
    return folder/(phase+"."+ext)


def read_receipt(folder, plan, phase, prior, artifact_sha=None):
    row = one(report_path(folder, phase), RUN)
    require(row["id"] == plan["id"] and row["phase"] == phase and row["exit_code"] == "0"
            and row["plan_sha"] == sha(encode(PLAN, plan)) and row["prior_sha"] == prior
            and row["tool_sha"] == plan["runner_sha" if phase == "run" else "verifier_sha"]
            and row["input_sha"] == plan["input_sha"] and row["basis_sha"] == plan["basis_sha"]
            and row["artifact_sha"] == rc.digest(folder/"product")
            and (artifact_sha is None or row["artifact_sha"] == artifact_sha)
            and (folder/"product").stat().st_size > 0
            and row["artifact_sha"] not in (plan["input_sha"], plan["basis_sha"]),
            "未成功执行、产物错版或尝试不一致 " + phase)
    require(rc.parse_time(row["started"]) <= rc.parse_time(row["ended"]) <= datetime.now(timezone.utc),
            "运行时间不符")
    for name in ("stdout", "stderr"):
        require(rc.digest(report_path(folder, phase, name)) == row[name+"_sha"], "运行日志改变")
    if phase == "check":
        expected = "".join(k + "\tPASS\n" for k in check_ids(plan["checks"]))
        require(report_path(folder, phase, "stdout").read_bytes() == expected.encode(),
                "预登记必验项未全部逐项通过")
    require(report_path(folder, phase, "started").read_text() == row["started"], "启动记录缺失或不一致")
    data = encode(RUN, row)
    require(data == report_path(folder, phase).read_bytes(), "凭据格式异常")
    return data


def checked_run(bundle):
    folder, plan, people, sources = bundle
    data = read_receipt(folder, plan, "run", "-")
    verify_signature(folder, "run", people[plan["executor"]], data)
    require(dispatch_context(plan, "RETURNED", rc.digest(folder/"product")) == plan["dispatch_sha"],
            "交回的派单依据已变化")
    return sha(data)


def consume(plan, phase):
    """Reserve this phase once across all worktrees on the executing station."""
    import next_action as na
    decision = plan["decision"]
    if decision == "DIRECT":
        decision = fingerprint(["TASK",plan["project"],plan["subject"]])
    journal = na.shared_history(Path(__file__).resolve().parents[2], decision)
    directory = journal.parent/"evidence-attempts"
    directory.mkdir(parents=True, exist_ok=True)
    # A fresh ticket for the same action and attempt is not another compute budget.
    stamp = fingerprint([plan[k] for k in ("project","kind","subject","decision","action","attempt")])
    try:
        create(directory/(stamp+"-"+phase), sha(encode(PLAN,plan)).encode())
    except FileExistsError as exc:
        raise ValueError("本轮已启动，若中断须核查历史并重开新尝试") from exc


def execute(bundle, workspace, phase, tool):
    """Explicit operator step, never called by review/preview. No automatic retry."""
    folder, plan, _, sources = bundle
    run = phase == "run"
    if run:
        require(dispatch_context(plan, "DISPATCHED") == plan["dispatch_sha"], "派单依据已变化")
    prior = "-" if run else checked_run(bundle)
    code = tool.read_bytes()
    require(sha(code) == plan["runner_sha" if run else "verifier_sha"], "执行程序与派单不符")
    # A partial job consumes its ticket too. Keep its marker and logs for diagnosis.
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        program = root/"entry.py"
        program.write_bytes(code)
        for name in ("input", "basis"):
            body = source(workspace, sources, plan[name]).read_bytes()
            require(sha(body) == plan[name+"_sha"], "输入在读取时变化")
            (root/name).write_bytes(body)
        if not run:
            (root/"product").write_bytes((folder/"product").read_bytes())
        consume(plan, phase)
        start = datetime.now(timezone.utc).isoformat()
        create(report_path(folder, phase, "started"), start.encode())
        # Single-file adapters have a fixed invocation. Never pass case-supplied commands,
        # private keys, authentication agents, cloud credentials or arbitrary environment.
        result = subprocess.run([sys.executable, "-IB", "entry.py", "input", "basis", "product"],
                                cwd=root, env={"PATH": "/usr/bin:/bin"}, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=120)
        end = datetime.now(timezone.utc).isoformat()
        for name in ("stdout", "stderr"):
            create(report_path(folder, phase, name), getattr(result, name))
        require((root/"product").is_file() and not (root/"product").is_symlink(),
                "执行不完整，无独立产物")
        product = (root/"product").read_bytes()
        if run:
            create(folder/"product", product)
        row = dict(id=plan["id"], phase=phase, plan_sha=sha(encode(PLAN, plan)), tool_sha=sha(code),
                   input_sha=plan["input_sha"], basis_sha=plan["basis_sha"], artifact_sha=sha(product),
                   started=start, ended=end, exit_code=str(result.returncode),
                   runtime=sys.implementation.name+"-"+sys.version.split()[0],
                   stdout_sha=sha(result.stdout), stderr_sha=sha(result.stderr), prior_sha=prior)
        create(report_path(folder, phase), encode(RUN, row))
        read_receipt(folder, plan, phase, prior)
        print("RECORDED", phase, plan["id"], "NO_TRANSFER")


def record_binding(records, workspace, bundle, phase):
    """Sign the actual latest event and the evidence it references, not a free-text verdict."""
    folder, plan, people, sources = bundle
    subject = plan["subject"]
    actor = plan["reviewer" if phase == "review" else "approver"]
    if plan["kind"] == "TASK":
        import review_board as rb
        require(phase == "review", "任务无需问题关闭票")
        proof = rc.table(records/"task-proof.tsv", rb.TASK_PROOF, key="task")[subject]
        chain = [e for e in rc.table(records/"task-history.tsv", rb.HISTORY).values()
                 if e["task"] == subject]
        require(chain and proof["verdict"] == "PASS" and proof["event"] == chain[-1]["id"]
                and chain[-1]["actor"] == people[actor]["name"] and chain[-1]["status"] == "通过"
                and all(proof[k] == plan[k] for k in ("input", "basis", "executor", "reviewer", "revision"))
                and sources[proof["artifact"]]["sha256"] == rc.digest(folder/"product"),
                "当前任务、参与者或派单产物不符")
        extra = proof
    else:
        chain = [e for e in rc.table(records/"events.tsv", rc.EVENTS).values() if e["issue"] == subject]
        require(chain and chain[-1]["action"] in ("ACCEPT", "CLOSE"), "未进入复核结果核验")
        if phase == "review" and chain[-1]["action"] == "CLOSE":
            chain = chain[:-1]
        require(chain and chain[-1]["action"] == ("ACCEPT" if phase == "review" else "CLOSE")
                and chain[-1]["actor"] == actor, "复核或批准身份未绑定事件")
        submission = next((e for e in reversed(chain) if e["action"] == "SUBMIT"), None)
        require(submission and submission["actor"] == plan["executor"]
                and submission["revision"] == plan["revision"]
                and rc.digest(folder/"product") in {sources[k]["sha256"] for k in rc.ids(submission["evidence"])},
                "复查未引用本次交回产物")
        extra = {name: rc.digest(records/name) if (records/name).is_file() else "-"
                 for name in ("candidates.tsv", "gates.tsv")}
    require(chain[-1]["revision"] == plan["revision"], "事件与派单非同版")
    refs = {ref for event in chain for ref in rc.ids(event["evidence"])}
    for ref in refs:
        source(workspace, sources, ref)
    return chain[-1]["id"], fingerprint([chain, extra, {k:sources[k] for k in refs}])


def decision_data(records, workspace, bundle, phase, prior="-"):
    folder, plan, people, _ = bundle
    run_sha = checked_run(bundle)
    check = read_receipt(folder, plan, "check", run_sha)
    require(rc.parse_time(one(folder/"check.tsv", RUN)["started"]) >=
            rc.parse_time(one(folder/"run.tsv", RUN)["ended"]), "先复核后运行")
    event, record = record_binding(records, workspace, bundle, phase)
    actor = plan["reviewer" if phase == "review" else "approver"]
    data = encode(DECISION, dict(id=plan["id"], phase=phase, plan_sha=sha(encode(PLAN, plan)),
                  run_sha=run_sha, check_sha=sha(check), event=event, record_sha=record,
                  actor=actor, prior_sha=prior))
    return data, people[actor]


def verified_decision(records, workspace, bundle, phase, prior="-"):
    data, who = decision_data(records, workspace, bundle, phase, prior)
    folder = bundle[0]
    require(report_path(folder, phase).read_bytes() == data, "裁决未绑定本版输入、交回物和最新事件")
    verify_signature(folder, phase, who, data)
    return sha(data)


def origin_problem(records, workspace, kind, subject, *, close=False):
    if records is None or workspace is None:
        return "无可核原始工作区"
    try:
        bundle = active(records, workspace, kind, subject)
        prior = verified_decision(records, workspace, bundle, "review")
        if close:
            verified_decision(records, workspace, bundle, "close", prior)
        return ""
    except FileNotFoundError:
        return "缺派单、执行或独立核验原件"
    except ERRORS as exc:
        return "来源未核实 · " + str(exc)[:145]


def arguments(sub):
    p = sub.add_parser("evidence", help="Prepare or verify externally authorized task/ER evidence")
    ops = p.add_subparsers(dest="operation", required=True)
    for op in ("plan", "run", "check", "review", "close", "inspect"):
        cmd = ops.add_parser(op)
        cmd.add_argument("records", type=Path)
        cmd.add_argument("--workspace", type=Path, required=True)
        cmd.add_argument("--kind", choices=("TASK","ER"), required=True)
        cmd.add_argument("--subject", required=True)
        if op == "plan":
            for key in ("revision","decision","action","input","basis","executor","reviewer","checks"):
                cmd.add_argument("--"+key, required=True)
            cmd.add_argument("--approver", default="-")
            cmd.add_argument("--attempt", type=int, required=True)
            cmd.add_argument("--runner", type=Path, required=True)
            cmd.add_argument("--verifier", type=Path, required=True)
        if op in ("run", "check"):
            cmd.add_argument("--tool", required=True, type=Path)


def command(a):
    try:
        if a.operation == "plan":
            prepare(a)
            return 0
        bundle = active(a.records, a.workspace, a.kind, a.subject)
        folder, plan = bundle[:2]
        if a.operation in ("run","check"):
            execute(bundle, a.workspace, a.operation, a.tool)
        elif a.operation in ("review","close"):
            prior = "-" if a.operation == "review" else verified_decision(a.records, a.workspace, bundle, "review")
            data, _ = decision_data(a.records, a.workspace, bundle, a.operation, prior)
            create(report_path(folder, a.operation), data)
            print("AWAIT_SIGNATURE", folder, a.operation, "NO_TRANSFER")
        else:
            problem = origin_problem(a.records, a.workspace, a.kind, a.subject, close=a.kind=="ER")
            require(not problem, problem)
            print("ORIGIN_VERIFIED", plan["id"], "NO_TRANSFER")
        return 0
    except ERRORS as exc:
        print("EVIDENCE_PENDING", str(exc)[:180], "NO_TRANSFER", file=sys.stderr)
        return 2
