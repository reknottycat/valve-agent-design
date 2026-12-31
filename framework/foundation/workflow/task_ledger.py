#!/usr/bin/env python3
"""Append-only task/iteration event ledger and frontend-ready projections.

SQLite is used as a local event store. The schema stores events only; current
task/iteration/flow views are derived projections, never mutable summary rows.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "workflow" / "workflow_templates.json"

PROJECT_RE = re.compile(r"^[A-Z][A-Z0-9]{1,7}$")
ITERATION_RE = re.compile(r"^IT-([A-Z][A-Z0-9]{1,7})-(\d{8})-(\d{2,})$")
TASK_RE = re.compile(r"^([A-Z][A-Z0-9]{1,7})-(E[0-3])-([A-Z]{2,8})-(\d{3})$")
RUN_RE = re.compile(r"^(.+)#R([1-9]\d*)$")
BLOCKER_RE = re.compile(r"^BLK-([A-Z][A-Z0-9]{1,7})-(\d{3})$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")

STATES = (
    "BACKLOG",
    "READY",
    "RUNNING",
    "BLOCKED",
    "WAITING_HUMAN",
    "REVIEW",
    "DONE",
    "CANCELLED",
    "SUPERSEDED",
)
TRANSITIONS = {
    "BACKLOG": {"READY", "CANCELLED"},
    "READY": {"RUNNING", "BLOCKED", "CANCELLED"},
    "RUNNING": {"READY", "BLOCKED", "WAITING_HUMAN", "REVIEW", "DONE", "CANCELLED"},
    "BLOCKED": {"READY", "RUNNING", "CANCELLED"},
    "WAITING_HUMAN": {"READY", "RUNNING", "REVIEW", "CANCELLED"},
    "REVIEW": {"RUNNING", "DONE", "WAITING_HUMAN", "CANCELLED"},
    "DONE": {"READY", "RUNNING", "SUPERSEDED", "CANCELLED"},
    "CANCELLED": set(),
    "SUPERSEDED": set(),
}
EVENT_TYPES = {
    "PROJECT_CREATED",
    "ITERATION_CREATED",
    "ITERATION_ACTIVATED",
    "ITERATION_CLOSED",
    "ITERATION_SUPERSEDED",
    "TASK_CREATED",
    "TASK_STATE_CHANGED",
    "RUN_STARTED",
    "RUN_FINISHED",
    "ARTIFACT_LINKED",
    "BLOCKER_OPENED",
    "BLOCKER_CLOSED",
}
VERDICTS = {"SUCCESS", "FAIL", "BLOCKED", "INTERRUPTED"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    project_id TEXT NOT NULL,
    iteration_id TEXT,
    task_id TEXT,
    run_id TEXT,
    event_type TEXT NOT NULL,
    actor_role TEXT,
    model TEXT,
    payload_json TEXT NOT NULL,
    receipt_sha TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_project ON events(project_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_iteration ON events(iteration_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id, seq);
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'EVENTS_APPEND_ONLY'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'EVENTS_APPEND_ONLY'); END;
"""


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def _require(condition, code):
    if not condition:
        raise ValueError(code)


@contextmanager
def _immediate(conn):
    _require(not conn.in_transaction, "TRANSACTION_ALREADY_ACTIVE")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _append(conn, project_id, event_type, *, iteration_id=None, task_id=None, run_id=None,
            actor_role=None, model=None, payload=None, receipt_sha=None, occurred_at=None):
    _require(bool(PROJECT_RE.fullmatch(project_id)), "BAD_PROJECT_ID")
    _require(event_type in EVENT_TYPES, "UNKNOWN_EVENT_TYPE " + event_type)
    _require(occurred_at is None or isinstance(occurred_at, str) and occurred_at, "BAD_OCCURRED_AT")
    body = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    cur = conn.execute(
        """INSERT INTO events
        (occurred_at, project_id, iteration_id, task_id, run_id, event_type, actor_role, model, payload_json, receipt_sha)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            occurred_at or now_iso(),
            project_id,
            iteration_id,
            task_id,
            run_id,
            event_type,
            actor_role,
            model,
            body,
            receipt_sha,
        ),
    )
    return cur.lastrowid


def load_events(conn, project_id=None, task_id=None):
    sql = "SELECT * FROM events"
    clauses = []
    params = []
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    if task_id:
        clauses.append("task_id = ?")
        params.append(task_id)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY seq"
    rows = conn.execute(sql, params).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json"))
        result.append(item)
    return result


def _project_internal(conn, project_id=None):
    events = load_events(conn, project_id=project_id)
    projects = {}
    iterations = {}
    tasks = {}
    blockers = {}
    last_iteration = defaultdict(list)

    for ev in events:
        pid = ev["project_id"]
        typ = ev["event_type"]
        payload = ev["payload"]
        if typ == "PROJECT_CREATED":
            projects[pid] = {"project_id": pid, "name": payload.get("name", pid), "created_at": ev["occurred_at"]}
        elif typ == "ITERATION_CREATED":
            iid = ev["iteration_id"]
            iterations[iid] = {
                "iteration_id": iid,
                "project_id": pid,
                "name": payload.get("name", iid),
                "status": "PLANNED",
                "created_at": ev["occurred_at"],
                "activated_at": None,
                "closed_at": None,
                "current": False,
            }
            last_iteration[pid].append(iid)
        elif typ == "ITERATION_ACTIVATED":
            iid = ev["iteration_id"]
            it = iterations.get(iid)
            if not it:
                continue
            for other in iterations.values():
                if other["project_id"] == pid and other["status"] == "ACTIVE" and other["iteration_id"] != iid:
                    other["status"] = "SUPERSEDED"
            it["status"] = "ACTIVE"
            it["activated_at"] = ev["occurred_at"]
        elif typ in {"ITERATION_CLOSED", "ITERATION_SUPERSEDED"}:
            iid = ev["iteration_id"]
            if iid in iterations:
                iterations[iid]["status"] = "CLOSED" if typ == "ITERATION_CLOSED" else "SUPERSEDED"
                iterations[iid]["closed_at"] = ev["occurred_at"]
        elif typ == "TASK_CREATED":
            tid = ev["task_id"]
            state = payload.get("initial_state", "BACKLOG")
            tasks[tid] = {
                "task_id": tid,
                "project_id": pid,
                "iteration_id": ev["iteration_id"],
                "title": payload.get("title", tid),
                "workstream": payload.get("workstream", ""),
                "phase": payload.get("phase", ""),
                "parent_id": payload.get("parent_id"),
                "depends_on": list(payload.get("depends_on", [])),
                "priority": payload.get("priority", "P2"),
                "acceptance": payload.get("acceptance", ""),
                "template_slug": payload.get("template_slug"),
                "state": state,
                "created_at": ev["occurred_at"],
                "updated_at": ev["occurred_at"],
                "runs": [],
                "artifacts": [],
                "blockers": [],
            }
        elif typ == "TASK_STATE_CHANGED":
            tid = ev["task_id"]
            if tid in tasks:
                tasks[tid]["state"] = payload.get("to_state", tasks[tid]["state"])
                tasks[tid]["updated_at"] = ev["occurred_at"]
        elif typ == "RUN_STARTED":
            tid = ev["task_id"]
            if tid in tasks:
                run = {
                    "run_id": ev["run_id"],
                    "actor_role": payload.get("role"),
                    "model": payload.get("model"),
                    "provider": payload.get("provider"),
                    "prompt_sha": payload.get("prompt_sha"),
                    "status": "OPEN",
                    "verdict": None,
                    "started_at": ev["occurred_at"],
                    "finished_at": None,
                    "summary": "",
                    "artifacts": [],
                    "evidence": [],
                    "cost": payload.get("cost"),
                    "receipt_sha": ev["receipt_sha"],
                }
                tasks[tid]["runs"].append(run)
        elif typ == "RUN_FINISHED":
            tid = ev["task_id"]
            if tid in tasks:
                for run in tasks[tid]["runs"]:
                    if run["run_id"] == ev["run_id"]:
                        run["status"] = "CLOSED"
                        run["verdict"] = payload.get("verdict")
                        run["finished_at"] = ev["occurred_at"]
                        run["summary"] = payload.get("summary", "")
                        run["artifacts"] = payload.get("artifacts", [])
                        run["evidence"] = payload.get("evidence", [])
                        run["cost"] = payload.get("cost", run.get("cost"))
                        run["receipt_sha"] = ev["receipt_sha"]
                        break
        elif typ == "ARTIFACT_LINKED":
            tid = ev["task_id"]
            if tid in tasks:
                item = {
                    "artifact_id": payload.get("artifact_id"),
                    "path": payload.get("path"),
                    "sha256": payload.get("sha256"),
                    "kind": payload.get("kind", "file"),
                    "run_id": ev["run_id"],
                    "linked_at": ev["occurred_at"],
                }
                tasks[tid]["artifacts"].append(item)
                for run in tasks[tid]["runs"]:
                    if run["run_id"] == ev["run_id"]:
                        if item not in run["artifacts"]:
                            run["artifacts"].append(item)
                        break
        elif typ == "BLOCKER_OPENED":
            bid = payload.get("blocker_id")
            if bid:
                blockers[bid] = {
                    "blocker_id": bid,
                    "project_id": pid,
                    "title": payload.get("title", bid),
                    "severity": payload.get("severity", "MEDIUM"),
                    "affected_tasks": list(payload.get("affected_tasks", [])),
                    "owner_role": payload.get("owner_role"),
                    "status": "OPEN",
                    "opened_at": ev["occurred_at"],
                    "closed_at": None,
                    "resolution": "",
                }
        elif typ == "BLOCKER_CLOSED":
            bid = payload.get("blocker_id")
            if bid in blockers:
                blockers[bid]["status"] = "CLOSED"
                blockers[bid]["closed_at"] = ev["occurred_at"]
                blockers[bid]["resolution"] = payload.get("resolution", "")

    for pid, proj in projects.items():
        active = [it for it in iterations.values() if it["project_id"] == pid and it["status"] == "ACTIVE"]
        if active:
            current = sorted(active, key=lambda x: x.get("activated_at") or "")[-1]
        else:
            ids = last_iteration.get(pid, [])
            current = iterations.get(ids[-1]) if ids else None
        proj["current_iteration"] = current["iteration_id"] if current else None
        if current:
            current["current"] = True

    for block in blockers.values():
        for tid in block["affected_tasks"]:
            if tid in tasks:
                tasks[tid]["blockers"].append(block["blocker_id"])

    for tid, task in tasks.items():
        task["is_current_iteration"] = (
            task["project_id"] in projects
            and projects[task["project_id"]]["current_iteration"] == task["iteration_id"]
        )
        task["latest_run"] = task["runs"][-1] if task["runs"] else None
        task["blockers_open"] = [bid for bid in task["blockers"] if blockers.get(bid, {}).get("status") == "OPEN"]

    flow_nodes = []
    flow_edges = []
    for tid in sorted(tasks):
        task = tasks[tid]
        flow_nodes.append(
            {
                "id": tid,
                "label": task["title"],
                "state": task["state"],
                "phase": task["phase"],
                "workstream": task["workstream"],
                "iteration_id": task["iteration_id"],
                "is_current_iteration": task["is_current_iteration"],
                "depends_on": task["depends_on"],
                "owner_role": task["latest_run"].get("actor_role") if task["latest_run"] else None,
                "model": task["latest_run"].get("model") if task["latest_run"] else None,
                "open_blockers": task["blockers_open"],
            }
        )
        for dep in task["depends_on"]:
            flow_edges.append({"from": dep, "to": tid, "type": "depends_on"})
    return {
        "projects": list(sorted(projects.values(), key=lambda x: x["project_id"])),
        "iterations": list(sorted(iterations.values(), key=lambda x: x["created_at"])),
        "tasks": list(sorted(tasks.values(), key=lambda x: x["task_id"])),
        "blockers": list(sorted(blockers.values(), key=lambda x: x["blocker_id"])),
        "flow": {"nodes": flow_nodes, "edges": flow_edges},
        "generated_at": now_iso(),
    }


def project(conn, project_id=None):
    return _project_internal(conn, project_id=project_id)


def _find_task(state, task_id):
    for task in state["tasks"]:
        if task["task_id"] == task_id:
            return task
    return None


def _find_iteration(state, iteration_id):
    for it in state["iterations"]:
        if it["iteration_id"] == iteration_id:
            return it
    return None


def create_project(conn, project_id, name="", occurred_at=None):
    _require(bool(PROJECT_RE.fullmatch(project_id)), "BAD_PROJECT_ID")
    state = _project_internal(conn)
    _require(not any(p["project_id"] == project_id for p in state["projects"]), "PROJECT_EXISTS")
    with conn:
        return _append(conn, project_id, "PROJECT_CREATED", payload={"name": name or project_id}, occurred_at=occurred_at)


def create_iteration(conn, project_id, iteration_id, name="", occurred_at=None):
    _require(bool(PROJECT_RE.fullmatch(project_id)), "BAD_PROJECT_ID")
    m = ITERATION_RE.fullmatch(iteration_id)
    _require(bool(m) and m.group(1) == project_id, "BAD_ITERATION_ID")
    state = _project_internal(conn, project_id)
    _require(any(p["project_id"] == project_id for p in state["projects"]), "UNKNOWN_PROJECT")
    _require(not any(i["iteration_id"] == iteration_id for i in state["iterations"]), "ITERATION_EXISTS")
    with conn:
        return _append(
            conn, project_id, "ITERATION_CREATED", iteration_id=iteration_id,
            payload={"name": name or iteration_id}, occurred_at=occurred_at,
        )


def activate_iteration(conn, iteration_id, occurred_at=None):
    pid = ITERATION_RE.fullmatch(iteration_id).group(1) if ITERATION_RE.fullmatch(iteration_id) else None
    _require(pid is not None, "BAD_ITERATION_ID")
    state = _project_internal(conn, pid)
    it = _find_iteration(state, iteration_id)
    _require(it is not None, "UNKNOWN_ITERATION")
    _require(it["status"] not in {"CLOSED", "SUPERSEDED"}, "ITERATION_NOT_ACTIVATABLE")
    with conn:
        return _append(
            conn, pid, "ITERATION_ACTIVATED", iteration_id=iteration_id,
            payload={"previous_current": next((p["current_iteration"] for p in state["projects"] if p["project_id"] == pid), None)},
            occurred_at=occurred_at,
        )


def close_iteration(conn, iteration_id, reason="", occurred_at=None):
    pid = ITERATION_RE.fullmatch(iteration_id).group(1) if ITERATION_RE.fullmatch(iteration_id) else None
    _require(pid is not None, "BAD_ITERATION_ID")
    state = _project_internal(conn, pid)
    it = _find_iteration(state, iteration_id)
    _require(it is not None, "UNKNOWN_ITERATION")
    _require(it["status"] != "CLOSED", "ITERATION_ALREADY_CLOSED")
    with conn:
        return _append(
            conn, pid, "ITERATION_CLOSED", iteration_id=iteration_id,
            payload={"reason": reason}, occurred_at=occurred_at,
        )


def _create_task(conn, project_id, iteration_id, task_id, title, workstream, *, parent_id=None,
                depends_on=(), priority="P2", acceptance="", initial_state="BACKLOG", template_slug=None,
                occurred_at=None):
    _require(bool(PROJECT_RE.fullmatch(project_id)), "BAD_PROJECT_ID")
    m = TASK_RE.fullmatch(task_id)
    _require(bool(m) and m.group(1) == project_id, "BAD_TASK_ID")
    _require(initial_state in STATES, "BAD_STATE")
    state = _project_internal(conn, project_id)
    iteration = _find_iteration(state, iteration_id)
    _require(iteration is not None and iteration["project_id"] == project_id, "UNKNOWN_ITERATION")
    _require(not any(t["task_id"] == task_id for t in state["tasks"]), "TASK_EXISTS")
    if parent_id:
        _require(any(t["task_id"] == parent_id for t in state["tasks"]), "UNKNOWN_PARENT")
    deps = list(dict.fromkeys(depends_on))
    for dep in deps:
        _require(dep != task_id and any(t["task_id"] == dep for t in state["tasks"]), "UNKNOWN_DEPENDENCY")
    payload = {
        "title": title,
        "workstream": workstream,
        "phase": m.group(2),
        "parent_id": parent_id,
        "depends_on": deps,
        "priority": priority,
        "acceptance": acceptance,
        "initial_state": initial_state,
        "template_slug": template_slug,
    }
    if initial_state in {"READY", "RUNNING"}:
        _require_runnable(state, {"iteration_id": iteration_id, "is_current_iteration": iteration["current"],
                                  "depends_on": deps, "blockers_open": []})
    return _append(
        conn, project_id, "TASK_CREATED", iteration_id=iteration_id, task_id=task_id,
        payload=payload, occurred_at=occurred_at,
    )


def create_task(conn, project_id, iteration_id, task_id, title, workstream, *, parent_id=None,
                depends_on=(), priority="P2", acceptance="", initial_state="BACKLOG", template_slug=None,
                occurred_at=None):
    with _immediate(conn):
        return _create_task(conn, project_id, iteration_id, task_id, title, workstream,
                            parent_id=parent_id, depends_on=depends_on, priority=priority,
                            acceptance=acceptance, initial_state=initial_state,
                            template_slug=template_slug, occurred_at=occurred_at)


def _require_runnable(state, task):
    iteration = _find_iteration(state, task["iteration_id"])
    _require(task["is_current_iteration"] and iteration is not None
             and iteration["status"] == "ACTIVE", "ITERATION_NOT_CURRENT_ACTIVE")
    _require(not task["blockers_open"], "TASK_HAS_OPEN_BLOCKERS " + ",".join(task["blockers_open"]))
    by_id = {t["task_id"]: t for t in state["tasks"]}
    incomplete = [dep for dep in task["depends_on"]
                  if dep not in by_id or by_id[dep]["state"] != "DONE"]
    _require(not incomplete, "DEPENDENCY_NOT_DONE " + ",".join(incomplete))


def set_task_state(conn, task_id, to_state, reason="", actor_role=None, occurred_at=None):
    m = TASK_RE.fullmatch(task_id)
    _require(bool(m), "BAD_TASK_ID")
    pid = m.group(1)
    with _immediate(conn):
        state = _project_internal(conn, pid)
        task = _find_task(state, task_id)
        _require(task is not None, "UNKNOWN_TASK")
        current = task["state"]
        _require(to_state in STATES, "BAD_STATE")
        _require(to_state != current, "STATE_UNCHANGED")
        _require(to_state in TRANSITIONS[current], f"BAD_TRANSITION {current}->{to_state}")
        if to_state in {"READY", "RUNNING"}:
            _require_runnable(state, task)
        return _append(
            conn, pid, "TASK_STATE_CHANGED", iteration_id=task["iteration_id"], task_id=task_id,
            actor_role=actor_role, payload={"from_state": current, "to_state": to_state, "reason": reason},
            occurred_at=occurred_at,
        )


def start_run(conn, task_id, role, model, provider=None, run_id=None, prompt_sha=None, occurred_at=None):
    m = TASK_RE.fullmatch(task_id)
    _require(bool(m), "BAD_TASK_ID")
    _require(bool(role) and bool(model), "ROLE_AND_MODEL_REQUIRED")
    pid = m.group(1)
    with _immediate(conn):
        state = _project_internal(conn, pid)
        task = _find_task(state, task_id)
        _require(task is not None, "UNKNOWN_TASK")
        _require(task["state"] in {"READY", "RUNNING"}, "TASK_NOT_READY")
        _require(not any(r["status"] == "OPEN" for r in task["runs"]), "RUN_ALREADY_OPEN")
        _require_runnable(state, task)
        if run_id is None:
            existing = set()
            for t in state["tasks"]:
                for r in t["runs"]:
                    existing.add(r["run_id"])
            n = 1
            while f"{task_id}#R{n}" in existing:
                n += 1
            run_id = f"{task_id}#R{n}"
        rm = RUN_RE.fullmatch(run_id)
        _require(bool(rm) and rm.group(1) == task_id, "BAD_RUN_ID")
        if any(r["run_id"] == run_id for r in task["runs"]):
            raise ValueError("RUN_EXISTS")
        if task["state"] == "READY":
            _append(
                conn, pid, "TASK_STATE_CHANGED", iteration_id=task["iteration_id"], task_id=task_id,
                actor_role=role, payload={"from_state": "READY", "to_state": "RUNNING", "reason": "run started"},
                occurred_at=occurred_at,
            )
        return _append(
            conn, pid, "RUN_STARTED", iteration_id=task["iteration_id"], task_id=task_id,
            run_id=run_id, actor_role=role, model=model,
            payload={"role": role, "model": model, "provider": provider, "prompt_sha": prompt_sha},
            occurred_at=occurred_at,
        )


def finish_run(conn, task_id, run_id, verdict, *, summary="", artifacts=None, evidence=None,
               cost=None, receipt_sha=None, to_state=None, actor_role=None, occurred_at=None):
    _require(verdict in VERDICTS, "BAD_VERDICT")
    m = TASK_RE.fullmatch(task_id)
    _require(bool(m), "BAD_TASK_ID")
    rm = RUN_RE.fullmatch(run_id)
    _require(bool(rm) and rm.group(1) == task_id, "BAD_RUN_ID")
    pid = m.group(1)
    with _immediate(conn):
        state = _project_internal(conn, pid)
        task = _find_task(state, task_id)
        _require(task is not None, "UNKNOWN_TASK")
        run = next((r for r in task["runs"] if r["run_id"] == run_id), None)
        _require(run is not None, "UNKNOWN_RUN")
        _require(run["status"] == "OPEN", "RUN_NOT_OPEN")
        if to_state is None:
            to_state = {"SUCCESS": "REVIEW", "FAIL": "READY", "BLOCKED": "BLOCKED", "INTERRUPTED": "READY"}[verdict]
        _require(to_state in STATES, "BAD_STATE")
        if to_state != task["state"]:
            _require(to_state in TRANSITIONS[task["state"]], f"BAD_TRANSITION {task['state']}->{to_state}")
        payload = {
            "verdict": verdict,
            "summary": summary,
            "artifacts": artifacts or [],
            "evidence": evidence or [],
            "cost": cost,
        }
        _append(
            conn, pid, "RUN_FINISHED", iteration_id=task["iteration_id"], task_id=task_id,
            run_id=run_id, actor_role=actor_role, receipt_sha=receipt_sha, payload=payload,
            occurred_at=occurred_at,
        )
        if to_state != task["state"]:
            _append(
                conn, pid, "TASK_STATE_CHANGED", iteration_id=task["iteration_id"], task_id=task_id,
                actor_role=actor_role, payload={"from_state": task["state"], "to_state": to_state, "reason": "run finished " + verdict},
                occurred_at=occurred_at,
            )
    return to_state


def link_artifact(conn, task_id, run_id, artifact_id, path, sha256, kind="file", occurred_at=None):
    m = TASK_RE.fullmatch(task_id)
    _require(bool(m), "BAD_TASK_ID")
    rm = RUN_RE.fullmatch(run_id)
    _require(bool(rm) and rm.group(1) == task_id, "BAD_RUN_ID")
    _require(bool(artifact_id) and bool(path), "ARTIFACT_ID_AND_PATH_REQUIRED")
    _require(bool(SHA_RE.fullmatch(sha256 or "")), "BAD_SHA256")
    pid = m.group(1)
    state = _project_internal(conn, pid)
    task = _find_task(state, task_id)
    _require(task is not None, "UNKNOWN_TASK")
    _require(any(r["run_id"] == run_id for r in task["runs"]), "UNKNOWN_RUN")
    with conn:
        return _append(
            conn, pid, "ARTIFACT_LINKED", iteration_id=task["iteration_id"], task_id=task_id,
            run_id=run_id, payload={"artifact_id": artifact_id, "path": path, "sha256": sha256, "kind": kind},
            occurred_at=occurred_at,
        )


def open_blocker(conn, project_id, blocker_id, title, affected_tasks=(), severity="MEDIUM",
                 owner_role=None, occurred_at=None):
    _require(bool(PROJECT_RE.fullmatch(project_id)), "BAD_PROJECT_ID")
    m = BLOCKER_RE.fullmatch(blocker_id)
    _require(bool(m) and m.group(1) == project_id, "BAD_BLOCKER_ID")
    state = _project_internal(conn, project_id)
    _require(any(p["project_id"] == project_id for p in state["projects"]), "UNKNOWN_PROJECT")
    task_ids = set(t["task_id"] for t in state["tasks"])
    affected = list(dict.fromkeys(affected_tasks))
    _require(all(tid in task_ids for tid in affected), "UNKNOWN_AFFECTED_TASK")
    _require(not any(b["blocker_id"] == blocker_id for b in state["blockers"]), "BLOCKER_EXISTS")
    with conn:
        return _append(
            conn, project_id, "BLOCKER_OPENED",
            payload={"blocker_id": blocker_id, "title": title, "affected_tasks": affected,
                     "severity": severity, "owner_role": owner_role},
            occurred_at=occurred_at,
        )


def close_blocker(conn, blocker_id, resolution="", occurred_at=None):
    m = BLOCKER_RE.fullmatch(blocker_id)
    _require(bool(m), "BAD_BLOCKER_ID")
    pid = m.group(1)
    state = _project_internal(conn, pid)
    blocker = next((b for b in state["blockers"] if b["blocker_id"] == blocker_id), None)
    _require(blocker is not None, "UNKNOWN_BLOCKER")
    _require(blocker["status"] == "OPEN", "BLOCKER_NOT_OPEN")
    with conn:
        return _append(
            conn, pid, "BLOCKER_CLOSED", payload={"blocker_id": blocker_id, "resolution": resolution},
            occurred_at=occurred_at,
        )


def plan_iteration(conn, project_id, iteration_id, workstreams, occurred_at=None):
    """Atomically fill missing template tasks in the requested workstreams.

    A template key is (iteration, workstream, slug). Explicit template
    depends_on entries use WORKSTREAM:SLUG; no implicit cross-stream edges.
    """
    _require(bool(PROJECT_RE.fullmatch(project_id)), "BAD_PROJECT_ID")
    templates = json.loads(TEMPLATES.read_text(encoding="utf-8"))["workstreams"]
    requested = list(dict.fromkeys(w.strip().upper() for w in workstreams if w.strip()))
    _require(requested and all(w in templates for w in requested), "UNKNOWN_WORKSTREAM")
    with _immediate(conn):
        state = _project_internal(conn, project_id)
        _require(any(p["project_id"] == project_id for p in state["projects"]), "UNKNOWN_PROJECT")
        it = _find_iteration(state, iteration_id)
        _require(it is not None and it["project_id"] == project_id, "UNKNOWN_ITERATION")
        _require(it["status"] in {"PLANNED", "ACTIVE"}, "ITERATION_NOT_PLANNABLE")
        existing = {}
        for task in state["tasks"]:
            if task["iteration_id"] == iteration_id and task["template_slug"]:
                key = f'{task["workstream"]}:{task["template_slug"]}'
                existing.setdefault(key, []).append(task)
        ids = {t["task_id"] for t in state["tasks"]}
        plan = {}
        for ws in requested:
            phase = templates[ws]["phase"]
            seqs = [int(m.group(4)) for tid in ids if (m := TASK_RE.fullmatch(tid))
                    and m.group(3) == ws]
            n = max(seqs, default=0) + 1
            previous = None
            for item in templates[ws]["tasks"]:
                key = f'{ws}:{item["slug"]}'
                _require(key not in plan, "DUPLICATE_TEMPLATE_SLUG " + key)
                matches = existing.get(key, [])
                _require(len(matches) <= 1, "AMBIGUOUS_TEMPLATE_TASK " + key)
                if matches:
                    tid = matches[0]["task_id"]
                else:
                    tid = f"{project_id}-{phase}-{ws}-{n:03d}"
                    ids.add(tid)
                    n += 1
                refs = ([previous] if previous else []) + item.get("depends_on", [])
                plan[key] = (tid, ws, item, list(dict.fromkeys(refs)))
                previous = key

        def resolve(ref):
            if ref in plan:
                return plan[ref][0]
            matches = existing.get(ref, [])
            _require(len(matches) <= 1, "AMBIGUOUS_TEMPLATE_TASK " + ref)
            _require(bool(matches), "TEMPLATE_DEPENDENCY_MISSING " + ref)
            return matches[0]["task_id"]

        pending = {}
        for key, (tid, ws, item, refs) in plan.items():
            deps = [resolve(ref) for ref in refs]
            if key in existing:
                _require(all(dep in existing[key][0]["depends_on"] for dep in deps),
                         "PLAN_EXISTING_DEPENDENCY_MISMATCH " + key)
            else:
                pending[key] = (tid, ws, item, deps)
        created = []
        available = {t["task_id"] for t in state["tasks"]}
        while pending:
            ready = [key for key, (_, _, _, deps) in pending.items() if set(deps) <= available]
            _require(bool(ready), "TEMPLATE_DEPENDENCY_CYCLE")
            # Pick the first feasible item to preserve prior stream ordering.
            key = ready[0]
            tid, ws, item, deps = pending.pop(key)
            _create_task(conn, project_id, iteration_id, tid, item["title"], ws,
                         depends_on=deps, acceptance=item["acceptance"],
                         template_slug=item["slug"], occurred_at=occurred_at)
            available.add(tid)
            created.append(tid)
    return created


def write_json(obj, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _cmd_project(conn, project_id, out):
    state = project(conn, project_id)
    if out:
        write_json(state, out)
    print(f"PROJECT {project_id} tasks={len(state['tasks'])} iterations={len(state['iterations'])} blockers={len(state['blockers'])}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="SQLite ledger path")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init")
    p = sub.add_parser("add-project"); p.add_argument("--id", required=True); p.add_argument("--name", default="")
    p = sub.add_parser("add-iteration"); p.add_argument("--project", required=True); p.add_argument("--id", required=True); p.add_argument("--name", default="")
    p = sub.add_parser("activate-iteration"); p.add_argument("--id", required=True)
    p = sub.add_parser("close-iteration"); p.add_argument("--id", required=True); p.add_argument("--reason", default="")
    p = sub.add_parser("add-task"); p.add_argument("--project", required=True); p.add_argument("--iteration", required=True)
    p.add_argument("--id", required=True); p.add_argument("--title", required=True); p.add_argument("--workstream", required=True)
    p.add_argument("--parent"); p.add_argument("--depends", action="append", default=[]); p.add_argument("--priority", default="P2")
    p.add_argument("--acceptance", default=""); p.add_argument("--state", default="BACKLOG"); p.add_argument("--slug")
    p = sub.add_parser("set-state"); p.add_argument("--task", required=True); p.add_argument("--state", required=True); p.add_argument("--reason", default="")
    p = sub.add_parser("start-run"); p.add_argument("--task", required=True); p.add_argument("--role", required=True); p.add_argument("--model", required=True)
    p.add_argument("--provider"); p.add_argument("--run-id"); p.add_argument("--prompt-sha")
    p = sub.add_parser("finish-run"); p.add_argument("--task", required=True); p.add_argument("--run-id", required=True); p.add_argument("--verdict", required=True)
    p.add_argument("--summary", default=""); p.add_argument("--receipt-sha"); p.add_argument("--to-state")
    p = sub.add_parser("open-blocker"); p.add_argument("--project", required=True); p.add_argument("--id", required=True); p.add_argument("--title", required=True)
    p.add_argument("--affected", action="append", default=[]); p.add_argument("--severity", default="MEDIUM")
    p = sub.add_parser("close-blocker"); p.add_argument("--id", required=True); p.add_argument("--resolution", default="")
    p = sub.add_parser("plan"); p.add_argument("--project", required=True); p.add_argument("--iteration", required=True); p.add_argument("--workstreams", required=True, help="comma-separated")
    p = sub.add_parser("project"); p.add_argument("--project", required=True); p.add_argument("--out")
    p = sub.add_parser("flow"); p.add_argument("--project", required=True); p.add_argument("--iteration"); p.add_argument("--out")
    p = sub.add_parser("history"); p.add_argument("--project", required=True); p.add_argument("--task"); p.add_argument("--out")

    args = parser.parse_args(argv)
    conn = connect(args.db)
    try:
        if args.command == "init":
            print("LEDGER_INIT", args.db)
        elif args.command == "add-project":
            create_project(conn, args.id, args.name)
        elif args.command == "add-iteration":
            create_iteration(conn, args.project, args.id, args.name)
        elif args.command == "activate-iteration":
            activate_iteration(conn, args.id)
        elif args.command == "close-iteration":
            close_iteration(conn, args.id, args.reason)
        elif args.command == "add-task":
            create_task(conn, args.project, args.iteration, args.id, args.title, args.workstream,
                        parent_id=args.parent, depends_on=args.depends, priority=args.priority,
                        acceptance=args.acceptance, initial_state=args.state, template_slug=args.slug)
        elif args.command == "set-state":
            set_task_state(conn, args.task, args.state, args.reason)
        elif args.command == "start-run":
            start_run(conn, args.task, args.role, args.model, provider=args.provider, run_id=args.run_id, prompt_sha=args.prompt_sha)
        elif args.command == "finish-run":
            finish_run(conn, args.task, args.run_id, args.verdict, summary=args.summary,
                       receipt_sha=args.receipt_sha, to_state=args.to_state)
        elif args.command == "open-blocker":
            open_blocker(conn, args.project, args.id, args.title, affected_tasks=args.affected, severity=args.severity)
        elif args.command == "close-blocker":
            close_blocker(conn, args.id, args.resolution)
        elif args.command == "plan":
            created = plan_iteration(conn, args.project, args.iteration, args.workstreams.split(","))
            print("PLAN", len(created), " ".join(created))
        elif args.command == "project":
            return _cmd_project(conn, args.project, args.out)
        elif args.command == "flow":
            state = project(conn, args.project)
            flow = state["flow"]
            if args.iteration:
                nodes = [n for n in flow["nodes"] if n["iteration_id"] == args.iteration]
                ids = {n["id"] for n in nodes}
                flow = {"nodes": nodes, "edges": [e for e in flow["edges"] if e["from"] in ids and e["to"] in ids]}
            if args.out:
                write_json(flow, args.out)
            print("FLOW nodes=", len(flow["nodes"]), "edges=", len(flow["edges"]))
        elif args.command == "history":
            events = load_events(conn, project_id=args.project, task_id=args.task)
            if args.out:
                write_json(events, args.out)
            print("HISTORY events=", len(events))
        return 0
    except ValueError as exc:
        print(f"LEDGER_ERROR {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
