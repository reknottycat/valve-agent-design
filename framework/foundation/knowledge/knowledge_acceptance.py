"""Bind a knowledge release to a completed task and independent, site-authorized findings."""
import sqlite3
import sys
from pathlib import Path

import knowledge_schema as ks
import ontology_patch as ontology
from ontology_patch import require

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import task_ledger

REVIEW = "id binding_sha reviewer human verdict claim scope finding challenge"


def task_snapshot(stack, root, proposal):
    path = root / "tasks.sqlite"
    require(path.is_file() and not path.is_symlink(), "TASK_LEDGER_REQUIRED")
    # Hold the task snapshot through the promotion commit. No task writes or initialization.
    conn = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None, timeout=5)
    stack.callback(conn.close)
    conn.row_factory = sqlite3.Row
    conn.execute("BEGIN IMMEDIATE")
    try:
        project = task_ledger.project(conn, proposal["project_id"])
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("TASK_LEDGER_INVALID") from exc
    tasks = [t for t in project["tasks"] if t["task_id"] == proposal["source_task"]]
    require(len(tasks) == 1 and tasks[0]["iteration_id"] == proposal["iteration_id"], "TASK_MISMATCH")
    task = tasks[0]
    run = task["latest_run"]
    require(run and run["run_id"] == proposal["source_run"] and run["status"] == "CLOSED"
            and run["verdict"] == "SUCCESS", "RUN_NOT_SUCCESSFUL")
    require(task["state"] == "DONE" and not task["blockers_open"] and task["is_current_iteration"]
            and any(it["iteration_id"] == task["iteration_id"] and it["status"] == "ACTIVE"
                    for it in project["iterations"]), "TASK_NOT_ACCEPTED")
    events = task_ledger.load_events(conn, proposal["project_id"], task["task_id"])
    bound = [e for e in events if e["run_id"] == run["run_id"]
             and e["event_type"] in ("RUN_STARTED", "RUN_FINISHED")]
    require([e["event_type"] for e in bound] == ["RUN_STARTED", "RUN_FINISHED"]
            and all(e["iteration_id"] == task["iteration_id"] for e in bound), "RUN_HISTORY")
    transitions = [e for e in events if e["event_type"] == "TASK_STATE_CHANGED"]
    require(transitions and transitions[-1]["seq"] > bound[-1]["seq"] and
            transitions[-1]["payload"].get("from_state") == "REVIEW" and
            transitions[-1]["payload"].get("to_state") == "DONE", "TASK_REVIEW_REQUIRED")
    return run, ks.sha256_text(ks.canonical_json(events))


def prepare(stack, root, db, proposal, state, today):
    """Compute what must be signed. Does not produce a verdict or a signature."""
    root = Path(root).resolve()
    run, history_sha = task_snapshot(stack, root, proposal)
    review = proposal["review"]
    require(review and review["decision"] == "APPROVE" and ks._safe_relative_path(review["review_ref"]),
            "REVIEW_REF_REQUIRED")
    folder = (root / review["review_ref"]).resolve()
    require(folder.is_relative_to(root) and folder.is_dir(), "REVIEW_PATH")
    path = folder / "ontology-patch.json"
    require(path.is_file() and not path.is_symlink(), "PATCH_REQUIRED")
    patch = ks.load_json(path)
    patch_sha = ks.sha256_text(ks.canonical_json(patch))
    require(run["receipt_sha"] == patch_sha, "RUN_PATCH_MISMATCH")
    ontology.validate(patch, proposal, state, root, today)
    binding = {
        "schema": "kb-acceptance/1", "root": str(root), "store": str(Path(db).resolve()),
        "proposal_sha": ks.sha256_text(ks.canonical_json(proposal)),
        "task_history_sha": history_sha, "patch_sha": patch_sha,
    }
    return folder, {"binding": binding, "binding_sha": ks.sha256_text(ks.canonical_json(binding)),
                    "patch": patch}


def verify_site(folder, proposal, patch, reviewer, human, data):
    # Use the existing protected registrar and signature verifier. No in-bundle identities.
    tools = str(Path(__file__).resolve().parents[2] / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    try:
        import execution_evidence as ev
    except ImportError as exc:
        raise ValueError("KB_SITE_VERIFIER_UNAVAILABLE") from exc
    try:
        tickets = ev.policy("active.tsv", ev.ACTIVE)
        active = [t for t in tickets.values() if t["kind"] == "KB"
                  and t["project"] == proposal["project_id"] and t["subject"] == proposal["source_task"]]
        require(len(active) == 1 and active[0]["plan_sha"] == ev.sha(data), "KB_TICKET_STALE")
        people = ev.policy("people.tsv", ev.IDENTITY)
        participants = [(patch["researcher"], "engineer"), (patch["owner"], "engineer"),
                        (reviewer, "reviewer")]
        if human != "-":
            participants.append((human, "approver"))
        for code, role in participants:
            require(people[code]["role"] == role, "KB_ROLE")
        names = {people[code]["name"].strip().casefold() for code, _ in participants}
        keys = {tuple(people[code]["public_key"].split()[:2]) for code, _ in participants}
        require(len(names) == len(keys) == len(participants), "KB_IDENTITY_REUSED")
        ev.verify_signature(folder, "kb-review", people[reviewer], data)
        if human != "-":
            ev.verify_signature(folder, "kb-approve", people[human], data)
        return active[0]["id"]
    except ev.ERRORS as exc:
        raise ValueError(f"KB_SITE_DENIED {exc}") from exc


def accept(stack, root, db, proposal, state, today):
    folder, packet = prepare(stack, root, db, proposal, state, today)
    review = proposal["review"]
    path = folder / "kb-review.tsv"
    require(path.is_file() and not path.is_symlink(), "KB_FINDINGS_REQUIRED")
    data = path.read_bytes()
    # Strict one-line-per-item TSV. Check and authenticate the very same bytes.
    lines = data.decode("utf-8").splitlines()
    columns = REVIEW.split()
    items = proposal["delta"]["items"]
    require(len(lines) == len(items) + 1 and lines[0].split("\t") == columns, "KB_REVIEW_COVERAGE")
    findings = []
    for item, line in zip(items, lines[1:]):
        cells = line.split("\t")
        require(len(cells) == len(columns) and all(s.strip() == s and s for s in cells), "KB_REVIEW_FIELDS")
        row = dict(zip(columns, cells))
        require(row["id"] == item["id"] and row["binding_sha"] == packet["binding_sha"], "KB_STALE_REVIEW")
        require(row["verdict"] == "ACCEPT" and row["claim"] == item["claim"] and row["scope"] == item["scope"]
                and all(ontology.text(row[k]) for k in ("finding", "challenge")), "KB_SEMANTIC_DISAGREEMENT")
        findings.append(row)
    reviewer, human = findings[0]["reviewer"], findings[0]["human"]
    require(all((r["reviewer"], r["human"]) == (reviewer, human) for r in findings), "KB_REVIEWERS")
    expected = human if review["reviewer_role"] == "HUMAN_APPROVER" else reviewer
    require(expected == review["reviewer"] and expected != "-" and reviewer != "-", "KB_REVIEWER_MISMATCH")
    participants = [packet["patch"]["researcher"], packet["patch"]["owner"], reviewer]
    if human != "-":
        participants.append(human)
    require(len({p.strip().casefold() for p in participants}) == len(participants), "KB_SELF_REVIEW")
    ticket = verify_site(folder, proposal, packet["patch"], reviewer, human, data)
    packet.update(ticket=ticket, findings=findings, review_sha=ks.sha256_text(data.decode("utf-8")))
    return packet
