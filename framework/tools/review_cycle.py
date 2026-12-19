"""Replay a technical issue log without changing, certifying or transmitting the product.

Replay alone checks declarations. review_step also authenticates ACCEPT and CLOSE.
A matching digest proves byte identity, never the truth of a review or mark.

Revision gates (plan line 37, P1-3). Two optional read-only tables may sit in
the records directory:

candidates.tsv  issue / revision / candidate_id / stage / counterexample /
                affected / path / sha256 / released_at
                The candidate the reviser saved separately, the stage it was
                opened in (RAW_MATERIAL or DESIGN_RATIONALE) and the moment it
                was released to the reviewer. candidate_id is the id the
                candidate carries in sources.tsv.

gates.tsv       id / gate
                The gates this ledger enforces as hard.

Two tiers. A directory that carries neither table has not joined the revision
gates: nothing is evaluated, no flag appears, and the candidate checks stay disabled. Signed origin is still required
for acceptance and closure. candidates.tsv enables the gates. gates.tsv names the gates
that are hard: a violation blocks that issue and a declaration without its
candidate ledger is invalid. A preview never converts an unverified source
into evidence merely because a path or a checksum was declared.

The gates and what they read
---------------------------
COUNTEREXAMPLE_NOT_RERUN
    A SUBMIT lacking the current candidate's registered counterexamples or a
    separate fresh check. Citations cannot prove how the check was performed.
CANDIDATE_NOT_REGISTERED
    A CHANGE that cites no registered candidate, a candidate that is not a
    source, or an issue whose rationale was opened without any original
    material registered.
CANDIDATE_REVISION_MISMATCH
    A candidate whose revision differs from the revision of the CHANGE event
    that cites it.
CANDIDATE_DIGEST_MISMATCH
    A candidate whose sha256 differs from the source ledger, or whose source
    file is missing or changed.
CANDIDATE_SCOPE_UNKNOWN
    A candidate whose affected areas exceed the impact of the issue.
RATIONALE_BEFORE_MATERIAL
    A design rationale released to the reviewer before the original material.
REJECT_WITHOUT_FALSIFIER
    A REJECT that does not cite the registered counterexample, so the
    condition that would overturn the rejection is not kept.

A gate proves bytes, roles and order. Whether the new version really solves
the problem, whether the reviewer's verdict holds and whether the falsification
condition was really kept are human judgements; no gate closes an issue or
releases anything. A closed review record is a review disposition: the
engineering sign-off and the physical release are judged separately, and the
next step of a closed issue keeps the NO_TRANSFER boundary.
"""
import csv
import hashlib
import re
from datetime import date, datetime, timezone
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def table(path, fields, key="id", *, empty=False):
    """Strict TSV. Use '-' only where absence is explicit."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        require(reader.fieldnames == fields.split(), f"columns: {path.name}")
        rows = {}
        for i, row in enumerate(reader, start=2):
            msg = f"{path.name}:{i}"
            require(None not in row and all(s and s.strip() == s and
                    not any(ord(c)<32 for c in s) for s in row.values()), "missing/dirty field " + msg)
            code = row[key]
            require(bool(re.fullmatch(r"[A-Za-z0-9][.A-Za-z0-9_-]{0,79}", code)), "bad id " + msg)
            require(code not in rows, "duplicate " + code)
            rows[code] = row
        require(empty or rows, "empty " + path.name)
        return rows


def ids(value):
    items = [] if value == "-" else value.split(",")
    require(all(items) and len(set(items)) == len(items), "empty or duplicate key " + value)
    return items


def parse_time(s):
    t = datetime.fromisoformat(s)
    require(t.utcoffset() is not None, "time zone missing " + s)
    return t


# action -> allowed predecessors, actor's function, visible label
RULES = {
    "FOUND": ([""], {"lead", "reviewer", "engineer"}, "待审"),
    "RETURN": (["FOUND", "SUBMIT", "ACCEPT"], {"lead", "reviewer"}, "退回"),
    "CHANGE": (["RETURN", "REJECT", "REOPEN", "CHANGE"], {"engineer"}, "在做"),
    "SUBMIT": (["CHANGE"], {"engineer"}, "已改待复审"),
    "REJECT": (["SUBMIT"], {"reviewer"}, "退回"),
    "ACCEPT": (["SUBMIT"], {"reviewer"}, "待审"),
    "CLOSE": (["ACCEPT"], {"approver"}, "通过"),
    "REOPEN": (["CLOSE"], {"lead", "reviewer", "approver"}, "退回"),
}
EVENTS = "id issue when action actor revision impact evidence summary"
PEOPLE = "id name role"
ISSUES = "id title level task returnTo owner cause impact before blocker next accept"
TASKS = "id title owner status work inputs outputs blocker next recipient accept updated depends links"
STATUS = {"已派", "已接", "在做", "待审", "退回", "已改待复审", "受阻", "通过"}

# The optional candidate ledger and the optional strict declaration.
CANDIDATES = "issue revision candidate_id stage counterexample affected path sha256 released_at"
GATES = "id gate"
STAGES = ("RAW_MATERIAL", "DESIGN_RATIONALE")
GATE_COUNTEREXAMPLE = "COUNTEREXAMPLE_NOT_RERUN"
GATE_RATIONALE = "RATIONALE_BEFORE_MATERIAL"
GATE_FALSIFIER = "REJECT_WITHOUT_FALSIFIER"
GATE_CANDIDATE_MISSING = "CANDIDATE_NOT_REGISTERED"
GATE_CANDIDATE_REVISION = "CANDIDATE_REVISION_MISMATCH"
GATE_CANDIDATE_DIGEST = "CANDIDATE_DIGEST_MISMATCH"
GATE_CANDIDATE_SCOPE = "CANDIDATE_SCOPE_UNKNOWN"
GATE_NAMES = (GATE_COUNTEREXAMPLE, GATE_RATIONALE, GATE_FALSIFIER,
              GATE_CANDIDATE_MISSING, GATE_CANDIDATE_REVISION,
              GATE_CANDIDATE_DIGEST, GATE_CANDIDATE_SCOPE)


def read_rows(path, fields):
    """Strict TSV without a unique key. Same rules as the other ledgers."""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t", strict=True)
        require(reader.fieldnames == fields.split(), "columns: " + Path(path).name)
        rows = []
        for i, row in enumerate(reader, start=2):
            require(None not in row and all(v and v.strip() == v and
                    not any(ord(c) < 32 for c in v) for v in row.values()),
                    "missing/dirty field " + Path(path).name + ":" + str(i))
            rows.append(row)
        return rows


def load_candidates(records, issues=None):
    """None means a legacy ledger. An enrolled but empty table still runs checks."""
    path = Path(records) / "candidates.tsv"
    if not path.is_file():
        require(not load_gates(records), "hard gates require candidates.tsv")
        return None
    rows = read_rows(path, CANDIDATES)
    for row in rows:
        if issues is not None:
            require(row["issue"] in issues, "orphan candidate " + row["candidate_id"])
        require(row["stage"] in STAGES, "bad candidate stage " + row["candidate_id"])
        require(row["revision"] != "-", "missing candidate revision " + row["candidate_id"])
        parse_time(row["released_at"])
    return rows


def load_gates(records):
    """The hard gates a records directory declares. A missing file is empty."""
    path = Path(records) / "gates.tsv"
    if not path.is_file():
        return set()
    gates = set()
    for row in read_rows(path, GATES):
        for name in row["gate"].split(","):
            name = name.strip()
            require(name in GATE_NAMES, "unknown gate " + name)
            gates.add(name)
    return gates


def finding(gate, issue, event, detail):
    """One gate finding. A flag, never a verdict."""
    return {"gate": gate, "issue": issue, "event": event, "detail": detail}


def gate_findings(issue, events, candidates, sources, valid, *, now=None):
    """Audit registrations and submissions within each issue *and revision*."""
    if candidates is None:
        return []
    now = now or datetime.now(timezone.utc)
    code = issue["id"]
    impact = set(ids(issue["impact"]))
    findings = []

    def flag(gate, detail, event="-"):
        findings.append(finding(gate, code, event, detail))

    raw, rationale = {}, {}
    author_files = set()
    for row in candidates:
        if row["issue"] != code:
            continue
        rev, key = row["revision"], row["candidate_id"]
        source = sources.get(key)
        if source is None:
            flag(GATE_CANDIDATE_MISSING, "候选未登记为原件 " + key)
        else:
            author_files.add(source["sha256"])
            if (source["sha256"] != row["sha256"] or source["path"] != row["path"]
                    or not valid.get(key)):
                flag(GATE_CANDIDATE_DIGEST, "候选路径、摘要或实际内容未核实 " + key)
        affected = set(ids(row["affected"]))
        if not affected or affected - impact:
            flag(GATE_CANDIDATE_SCOPE, "候选影响范围缺失或超出问题范围 " + key)
        if parse_time(row["released_at"]) > now:
            flag(GATE_RATIONALE, "资料开放时间尚未到达 " + key)
        group = raw if row["stage"] == "RAW_MATERIAL" else rationale
        group.setdefault(rev, []).append(row)

    for rev, notes in rationale.items():
        materials = raw.get(rev, [])
        if not materials:
            flag(GATE_CANDIDATE_MISSING, "未登记同版原始资料 " + rev)
        elif {r["sha256"] for r in notes} & {r["sha256"] for r in materials}:
            flag(GATE_RATIONALE, "设计理由与原始资料内容相同，未隔离 " + rev)
        elif (min(parse_time(r["released_at"]) for r in notes)
              <= max(parse_time(r["released_at"]) for r in materials)):
            flag(GATE_RATIONALE, "未在全部同版原始资料之后开放设计理由 " + rev)

    previous = set()
    changed, registered = set(), set()
    for event in events:
        op, rev, eid = event["action"], event["revision"], event["id"]
        cited = set(ids(event["evidence"]))
        signatures = {sources[k]["sha256"] for k in cited if k in sources}
        if op in ("ACCEPT", "REJECT", "CLOSE"):
            # A report already registered as author material is not an
            # independent record, even when reissued under an unused source id.
            fresh = signatures - previous
            require(not fresh or fresh - author_files,
                    f"{code} {eid} author material used as independent disposition")
        if op == "CHANGE":
            chosen = [r for r in raw.get(rev, []) if r["candidate_id"] in cited]
            changed = {r["candidate_id"] for r in chosen}
            registered = {k for r in chosen for k in ids(r["counterexample"])}
            if not chosen:
                if any(r["candidate_id"] in cited for group in raw.values() for r in group):
                    flag(GATE_CANDIDATE_REVISION, "候选版本与改版版本不一致", eid)
                flag(GATE_CANDIDATE_MISSING, "改版未引用同版原始候选", eid)
            # A changed note beside the *same* candidate does not make it new.
            if any(r["sha256"] in previous for r in chosen):
                flag(GATE_CANDIDATE_REVISION, "沿用旧内容的候选不能充当改版", eid)
        elif op == "SUBMIT":
            if not changed or not changed <= cited:
                flag(GATE_CANDIDATE_MISSING, "交回件未包含本次改件", eid)
            # A generic FOUND record or evidence from another revision cannot
            # substitute for the named counterexample and the fresh check.
            excluded = {r["sha256"] for r in rationale.get(rev, [])}
            excluded.update(sources[k]["sha256"] for k in registered if k in sources)
            if (not registered or not registered <= cited or registered & changed
                    or not all(valid.get(k) for k in registered)
                    or not signatures - previous - excluded):
                flag(GATE_COUNTEREXAMPLE, "未同时引用登记反例与新复查记录", eid)
        elif op in ("ACCEPT", "REJECT"):
            if any(parse_time(r["released_at"]) > parse_time(event["when"])
                   for r in raw.get(rev, [])):
                flag(GATE_RATIONALE, "独立裁决早于同版原始资料开放", eid)
            if op == "REJECT" and not any(valid.get(k) for k in registered & cited):
                flag(GATE_FALSIFIER, "退回未保留同版推翻条件", eid)
        previous.update(signatures)
    return findings


def gate_check(findings, hard):
    """Raise when the directory declares a violated gate as hard.

    The caller decides the tier. Without a candidate ledger no gate is
    evaluated at all, so an old volume never fails to replay.
    """
    for item in findings:
        if item["gate"] in hard:
            raise ValueError(item["issue"] + " " + item["event"] + " " + item["gate"]
                             + " " + item["detail"])
    return findings


def replay(issue, events, people, valid, *, now, fingerprints=None):
    """valid maps evidence ids to availability. Recheck every affected area on each submission."""
    required = set(ids(issue["impact"]))
    require(required, "no affected area " + issue["id"])
    previous = revision = ""
    stamp = None
    authors, revisions = set(), set()
    reviewer = author = ""
    previous_files, changes = set(), set()
    history, gaps = [], []
    last_edit = "原版未改"
    for event in events:
        eid = event["id"]
        def check(ok, what):
            require(ok, f"{issue['id']} {eid} {what}")
        check(event["issue"] == issue["id"], "wrong issue")
        when = parse_time(event["when"])
        check((not stamp or when > stamp) and when <= now, "event time")
        stamp = when
        op = event["action"]
        check(op in RULES, "unknown action")
        permitted, roles, status = RULES[op]
        check(previous in permitted, "out of sequence " + op)
        check(event["actor"] in people, "unknown actor")
        actor = people[event["actor"]]
        name = actor["name"]
        check(name != "-", "missing actor identity")
        check(actor["role"] in roles, "wrong role")
        rev = event["revision"]
        check(rev != "-" and event["summary"] != "-", "missing revision or disposition")
        if op == "CHANGE":
            check(rev not in revisions, "change requires fresh revision")
            authors.add(name)
            author = event["actor"]
            revision = rev
            last_edit = event["summary"]
            reviewer = ""
        elif op == "FOUND":
            revision = rev
        else:
            check(revision == rev, "revision mismatch")
        revisions.add(rev)
        ref = ids(event["evidence"])
        check(ref, "missing evidence")
        for code in ref:
            check(code in valid, "unknown evidence " + code)
            if not valid[code]:
                gaps.append(code)
        signatures = {fingerprints[k] if fingerprints else k for k in ref}
        impact = set(ids(event["impact"]))
        check(impact and not impact - required, "affected scope unknown")
        if op in {"SUBMIT", "ACCEPT", "CLOSE"}:
            check(impact == required, "incomplete impact review")
        if op == "CHANGE":
            check(signatures - previous_files, "no changed artifact")
            changes = signatures - previous_files
        if op == "SUBMIT":
            check(event["actor"] == author and signatures & changes, "no matching correction")
            check(signatures - previous_files, "fresh impact check required apart from correction")
        if op in {"ACCEPT", "REJECT", "CLOSE"}:
            check(name not in authors, "self-review")
        if op in {"ACCEPT", "CLOSE"} and "accept" in issue:
            check(issue["accept"] != "-", "missing acceptance condition")
        if op in {"ACCEPT", "REJECT"}:
            check(signatures - previous_files, "separate review required")
            reviewer = name
        if op == "CLOSE":
            check(name != reviewer, "self-approval")
            check(signatures - previous_files, "missing independent disposition")
        previous_files.update(signatures)
        previous = op
        history.append((event, name, status))
    require(history, "no history " + issue["id"])
    return {"history": history, "status": "受阻" if gaps else status, "revision": revision,
            "gaps": sorted(set(gaps)), "after": last_edit, "action": previous}


def next_step(issue, log, tasks=None, people=None, gates=None):
    """The one next step implied by the replayed log. Read-only; it never dispatches.

    A submitted item waits for an independent reviewer and is never sent back to
    the designer. Missing evidence, a missing acceptance condition or an unowned
    item stay visible and cannot be skipped by a later refresh.

    gates are the revision gate findings of the issue. They are appended to the
    flags as hints. They never change the state, the owner or the dispatch.
    """
    tasks = tasks or {}
    people = people or {}
    gaps = sorted(set(log.get("gaps") or []))
    action = log.get("action")
    history = log.get("history") or []
    last = history[-1][0]["id"] if history else "-"
    authors = {name for event, name, _ in history if event["action"] == "CHANGE"}
    author = history[-1][1] if history else ""
    task = tasks.get(issue.get("task", ""), {})
    if action in ("RETURN", "REJECT", "REOPEN", "CHANGE"):
        task = tasks.get(issue.get("returnTo", ""), task)
    depends = task.get("depends", "-") or "-"
    owner = task.get("owner", "-") or "-"
    flags = []
    for item in gates or []:
        name = item["gate"] if isinstance(item, dict) else str(item)
        if name and name not in flags:
            flags.append(name)
    areas = [a.strip() for a in (issue.get("impact", "") or "").split(",") if a.strip()]
    if gaps:
        return {"issue": issue["id"], "state": "BLOCKED", "action": "核对缺失证据后重放原反例",
                "owner": owner, "depends": depends, "resume_if": ",".join(gaps),
                "dispatch": "NO", "node": areas[0] if areas else issue["id"], "event": last,
                "blocker": issue.get("blocker", "-"), "accept": issue.get("accept", "-"),
                "next": issue.get("next", "-"),
                "flags": ",".join(flags + ["MISSING_EVIDENCE"])}
    def others(role):
        return [p["name"] for p in people.values()
                if p.get("role") == role and p.get("name") not in authors | {author, "-"}]
    if action == "SUBMIT":
        state, text, dispatch = "WAIT_REVIEW", "等待独立复审并交回裁决", "NO"
        candidates = others("reviewer")
        owner = candidates[0] if candidates else "-"
        if not candidates:
            flags.append("NO_REVIEWER")
    elif action in ("RETURN", "REJECT", "REOPEN", "CHANGE"):
        state, text, dispatch = "REDESIGN", issue.get("next", "-"), "YES"
        if text == "-":
            text = "按原问题号确认整改范围与复查方法"
        owner = issue.get("owner", "-") or "-"
    elif action == "ACCEPT":
        state, text, dispatch = "WAIT_APPROVAL", "由有权批准人按新处置依据关闭", "NO"
        candidates = others("approver")
        owner = candidates[0] if candidates else "-"
        if not candidates:
            flags.append("NO_APPROVER")
    elif action == "CLOSE":
        # Closing the review record settles the correction loop only. The
        # engineering sign-off and the physical release are judged separately.
        state, text, dispatch = "CLOSED", "无", "NO"
        owner = "-"
        flags.append("NO_TRANSFER")
    else:
        state, text, dispatch = "OPEN", "按原问题号确认范围并指定承接人", "YES"
        owner = issue.get("owner", "-") or "-"
    if state != "CLOSED" and (issue.get("accept", "-") or "-").strip() in ("", "-"):
        # Without a review condition no state may pass, not only the review state.
        flags.append("MISSING_ACCEPT")
        dispatch = "NO"
    if state != "CLOSED" and owner in ("", "-"):
        flags.append("NO_OWNER")
        dispatch = "NO"
    resume = {"WAIT_REVIEW": "独立复审回执到位",
              "WAIT_APPROVAL": "批准处置依据到位",
              "REDESIGN": "新版本与原反例复查交回",
              "OPEN": issue.get("next", "-"),
              "CLOSED": "-"}.get(state, issue.get("next", "-"))
    if state in ("OPEN", "REDESIGN") and task.get("status") == "受阻":
        flags.append("TASK_BLOCKED")
        dispatch = "NO"
        text = "仅准备允许的核查，暂停受阻操作。" + text
        resume = "核实恢复条件。" + task.get("blocker", "-") + " " + task.get("next", "-")
    return {"issue": issue["id"], "state": state, "action": text, "owner": owner,
            "depends": depends, "resume_if": resume, "dispatch": dispatch,
            "node": areas[0] if areas else issue["id"], "event": last,
            "blocker": issue.get("blocker", "-"),
            "accept": issue.get("accept", "-"), "next": issue.get("next", "-"),
            "flags": ",".join(flags) or "-"}


def local_source(root, value):
    """Return a workspace-local evidence path, including after resolving links."""
    root = Path(root).resolve()
    path = Path(value)
    require(not path.is_absolute() and ".." not in path.parts and
            value != "-" and "\\" not in value, "non-local source " + value)
    target = (root / path).resolve()
    require(root in target.parents, "source outside workspace " + value)
    return target


def source_availability(sources, workspace=None):
    """Unexamined paths and chat links are not verified file evidence."""
    valid = {}
    for key, row in sources.items():
        valid[key] = False
        if workspace is None or row["path"].startswith("codex:"):
            continue
        try:
            target = local_source(workspace, row["path"])
            valid[key] = target.is_file() and digest(target) == row["sha256"]
        except (OSError, RuntimeError, ValueError):
            pass
    return valid


def review_step(issue, events, people, tasks, sources, valid, candidates, hard, now, *, records=None, workspace=None):
    """Replay one ledger chain and project gate failures onto that issue alone."""
    events = list(events)
    log = replay(issue, events, people, valid, now=now,
                 fingerprints={k: r["sha256"] for k, r in sources.items()})
    findings = gate_findings(issue, events, candidates, sources, valid, now=now)
    violations = [f for f in findings if f["gate"] in hard]
    if violations:
        log["gaps"].extend(f["event"] + " " + f["gate"] + " " + f["detail"]
                           for f in violations)
        log["status"] = "受阻"
    origin = ""
    if log["action"] in ("ACCEPT", "CLOSE") and not log["gaps"]:
        try:
            from execution_evidence import origin_problem
        except ImportError:
            origin = "缺来源核验工具"
        else:
            origin = origin_problem(records, workspace, "ER", issue["id"], close=log["action"] == "CLOSE")
        if origin:
            log["gaps"].append(origin)
            log["status"] = "受阻"
    step = next_step(issue, log, tasks, people, findings)
    if origin:
        step.update(action="核验执行、复审及关闭来源，不得据申报销项",
                    flags=step["flags"]+",UNVERIFIED_ORIGIN,NO_TRANSFER")
    log["origin"] = origin
    if violations:
        step["action"] = "补齐改版和独立复审依据后按原问题号复查"
        step["flags"] += ",HARD_GATE"
    return log, step


def issue_states(records, workspace=None, now=None):
    """Read-only view. Missing originals or invalid histories block their own issues."""
    records = Path(records)
    issues = table(records / "issues.tsv", ISSUES, empty=True)
    events = table(records / "events.tsv", EVENTS, empty=True)
    require(all(e["issue"] in issues for e in events.values()), "orphan event")
    people = table(records / "people.tsv", PEOPLE)
    require(len({p["name"] for p in people.values()}) == len(people), "identity reused across roles")
    tasks = table(records / "tasks.tsv", TASKS)
    sources = table(records / "sources.tsv", "id label path sha256")
    valid = source_availability(sources, workspace)
    now = now or datetime.now(timezone.utc)
    candidates = load_candidates(records, issues)
    hard = load_gates(records)
    states = {}
    for code, row in issues.items():
        chain = [e for e in events.values() if e["issue"] == code]
        try:
            _, step = review_step(row, chain, people, tasks, sources, valid, candidates, hard, now,
                                  records=records, workspace=workspace)
        except ValueError as exc:
            # This is a next-work view, not an edit to the authoritative log.
            step = next_step(row, {"gaps": [str(exc)]}, tasks, people)
            step.update(event=chain[-1]["id"] if chain else "-", action="核对该问题的历史记录",
                        flags="INVALID_HISTORY")
        if workspace is None:
            step["flags"] += ",UNVERIFIED_WORKSPACE"
            step["resume_if"] = "指定原工作区并核对原件。" + step["resume_if"]
        states[code] = step
    return issues, states


NORMS = ("id code edition source locator checked effective until currency text use "
         "application binding affected decision")


def standard(row, *, on):
    """Screen the declared version and use at the time of citation or hand-off.

    An old locked contract goes back for applicability review, not silent auto-upgrade.
    'CONTEXT' includes bibliographic comparisons and counterexamples only.
    """
    code = row["id"]
    use, state = row["use"], row["currency"]
    require(use in {"CONTEXT", "CANDIDATE", "CONTRACT"}, "bad use " + code)
    require(row["text"] in {"OFFICIAL_LIST", "EXCERPT", "READ", "UNAVAILABLE"}, "bad reading " + code)
    require(state in {"CURRENT", "SUPERSEDED", "FUTURE", "UNKNOWN"}, "bad state " + code)
    require(all(row[k] != "-" for k in ("code", "edition", "locator", "affected", "decision")), "incomplete source " + code)
    require(re.fullmatch(r"https://[^\s]+", row["source"]), "public source " + code)
    check = date.fromisoformat(row["checked"])
    begin = date.fromisoformat(row["effective"]) if row["effective"] != "-" else None
    end = date.fromisoformat(row["until"]) if row["until"] != "-" else None
    require(check <= on and (not begin or not end or begin < end), "date conflict " + code)
    require(row["application"] in {"OPEN", "IN_SCOPE", "EXCLUDED"}, "scope " + code)
    problems = []
    if begin and begin > on:
        current = "FUTURE"
    elif end and on >= end:
        current = "SUPERSEDED"
    else:
        current = state
    crossed = (state == "FUTURE" and begin and on >= begin) or (
        state == "SUPERSEDED" and end and on < end)
    if current != state or check != on or crossed:
        problems.append("RECHECK_STATUS")
    if use != "CONTEXT":
        if current != "CURRENT":
            problems.append("CHECK_LOCKED_EDITION" if use == "CONTRACT" else "NOT_CURRENT")
        if row["application"] != "IN_SCOPE":
            problems.append("CHECK_SCOPE")
        if row["text"] != "READ":
            problems.append("READ_ORIGINAL")
        if row["binding"] == "-":
            problems.append("CONFIRM_CONTRACT")
    return current, problems
