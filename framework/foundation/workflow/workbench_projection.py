#!/usr/bin/env python3
"""Read-only, versioned workbench view over the existing ledgers; no scheduler."""
import argparse
from contextlib import contextmanager, ExitStack, closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urlsplit

import task_ledger as ledger

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "knowledge"))
import promotion

STAGES = (
    ("foundation", "研发底座", {"REQ"}),
    ("knowledge", "知识库", {"KB"}),
    ("tools", "MCP/工具", {"ENV"}),
    ("workbench", "工作台", {"DES"}),
    ("execution_review", "研发执行与审核", {"CAD", "CAE", "BOM", "VER", "DEL"}),
)
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:#/-]{0,127}")
SHA = re.compile(r"[0-9a-f]{64}")
MODES = {"LEDGER_SNAPSHOT", "OFFLINE_SNAPSHOT"}


def iso_now():
    return datetime.now(timezone.utc).isoformat()


def safe_id(value, *, model=False):
    """Only structured identifiers, not arbitrary notes, paths, or URLs."""
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        return None
    if (".." in value or "//" in value or ("/" in value and not model)
            or value.lower().startswith(("sk-", "ghp_", "github_pat_", "ssh-", "users/", "home/", "private/"))):
        return None
    if model and value.count("/") > 1:
        return None
    return value


def safe_time(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return value if dt.tzinfo else None
    except ValueError:
        return None


@contextmanager
def _read_transaction(conn):
    if conn is None or conn.in_transaction:
        yield
        return
    conn.execute("BEGIN")
    try:
        yield
    finally:
        conn.rollback()


def open_readonly(path):
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def _conversation(task_id, run_id, verified_refs):
    result = {"status": "UNVERIFIED", "session_id": None, "uri": None}
    if not run_id:
        return result
    matches = [r for r in verified_refs if r.get("verified") is True
               and r.get("task_id") == task_id and r.get("run_id") == run_id]
    if len(matches) != 1:
        return result
    ref = matches[0]
    sid = safe_id(ref.get("session_id"))
    if sid is None or "/" in sid:
        return result
    result.update(status="VERIFIED_REFERENCE", session_id=sid)
    uri = ref.get("uri")
    if isinstance(uri, str):
        try:
            u = urlsplit(uri)
            # Never generate a URL from a task/run ID. Only pass trusted native
            # reference for this exact session, no query, fragment, or credentials.
            if (u.scheme in {"chatgpt-conversation", "orca", "codex"}
                    and not u.query and not u.fragment and not u.username
                    and not u.password and not u.port
                    and (u.netloc == sid and not u.path or
                         u.netloc in {"conversation", "session"} and u.path == "/" + sid)):
                result["uri"] = uri
        except ValueError:
            pass
    return result


def _task_view(task, all_tasks, active, refs):
    task_id = task["task_id"]
    latest = task.get("latest_run") or {}
    run_id = safe_id(latest.get("run_id"))
    wait = []
    if not active:
        wait.append({"code": "ITERATION_NOT_CURRENT_ACTIVE", "ref": task["iteration_id"]})
    for blocker in task.get("blockers_open", []):
        wait.append({"code": "OPEN_BLOCKER", "ref": safe_id(blocker)})
    for dep in task.get("depends_on", []):
        if all_tasks.get(dep, {}).get("state") != "DONE":
            wait.append({"code": "DEPENDENCY_NOT_DONE", "ref": safe_id(dep)})
    state = task["state"]
    if state == "WAITING_HUMAN":
        wait.append({"code": "HUMAN_DECISION_REQUIRED", "ref": task_id})
    if state == "BLOCKED" and not wait:
        wait.append({"code": "BLOCKER_DETAILS_UNKNOWN", "ref": task_id})
    if state in {"DONE", "CANCELLED", "SUPERSEDED"}:
        action = "VIEW_RECORD"
    elif wait:
        action = "RESOLVE_WAIT_REASONS"
    else:
        action = {"BACKLOG": "PREPARE_TASK", "READY": "CHECK_AND_START",
                  "RUNNING": "INSPECT_RUN", "REVIEW": "REQUEST_REVIEW"}.get(state, "INSPECT_TASK")
    evidence = []
    for item in task.get("artifacts", []):
        artifact_id, sha, artifact_run = safe_id(item.get("artifact_id")), item.get("sha256"), safe_id(item.get("run_id"))
        if artifact_id and isinstance(sha, str) and SHA.fullmatch(sha) and artifact_run:
            record = {"artifact_id": artifact_id, "sha256": sha, "run_id": artifact_run}
            if item.get("kind") == "workbench_verification_context":
                record["kind"] = "workbench_verification_context"
            evidence.append(record)
    return {"task_id": task_id, "run_id": run_id, "owner_role": safe_id(latest.get("actor_role")),
            "model": safe_id(latest.get("model"), model=True), "status": state,
            "workstream": safe_id(task.get("workstream")), "template_slug": safe_id(task.get("template_slug")),
            "wait_reasons": wait, "next_action": action, "observed_at": safe_time(task.get("updated_at")),
            "source": "task_ledger", "run_status": latest.get("status"), "run_verdict": latest.get("verdict"),
            "conversation": _conversation(task_id, run_id, refs), "evidence": evidence}


def _stage_status(tasks, active):
    if not tasks:
        return "NOT_PLANNED"
    states = {t["status"] for t in tasks}
    if states <= {"DONE", "CANCELLED", "SUPERSEDED"}:
        return "DONE" if states == {"DONE"} else "CLOSED"
    if not active:
        return "NOT_ACTIVE"
    if "RUNNING" in states:
        return "RUN_RECORDED"
    if "REVIEW" in states:
        return "REVIEW"
    if any(t["status"] == "READY" and not t["wait_reasons"] for t in tasks):
        return "READY"
    if any(t["status"] not in {"DONE", "CANCELLED", "SUPERSEDED"} and t["wait_reasons"] for t in tasks):
        return "WAITING"
    return "PLANNED"


def _environment(conn):
    if conn is None:
        return {"status": "UNKNOWN", "mcp": [], "ssh": [], "software": []}
    # Reuse newer registry's safe projection when available, preserving baseline compatibility.
    sys.path.insert(0, str(ROOT / "env"))
    import env_registry as env
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if hasattr(env, "environment_readiness") and {"mcp_evidence", "ssh_hosts"} <= tables:
        raw = env.environment_readiness(conn)
    else:
        raw = {
            "mcp": [{**dict(row), "config_status": "CONFIGURED", "protocol_status": "UNVERIFIED"}
                    for row in conn.execute("SELECT name,transport,status AS transport_status,last_checked AS transport_checked_at FROM mcp_servers")],
            "ssh": [],
            "software": [{**dict(row), "engineering_status": "CANDIDATE"}
                         for row in conn.execute("SELECT host,name,interface,status,updated_at FROM capabilities")],
        }
    # Strict field allowlist, no endpoint, command, argument, env, license or notes.
    fields = {
        "mcp": ("name", "transport", "config_status", "transport_status", "transport_checked_at",
                "protocol_status", "protocol_version", "tool_names", "observed_at", "next_action"),
        "ssh": ("alias", "config_status", "connection_status", "observed_at", "next_action"),
        "software": ("host", "name", "interface", "status", "updated_at", "engineering_status", "next_action"),
    }
    result = {"status": "REGISTERED_METADATA", "scope": "HOST_REGISTRY_NOT_PROJECT_BOUND"}
    for kind, allowed in fields.items():
        result[kind] = []
        for row in raw.get(kind, []):
            entry = {k: (safe_time(row[k]) if k.endswith("_at") else safe_id(row[k]))
                     for k in allowed if k in row and k != "tool_names"}
            if "tool_names" in row:
                entry["tool_names"] = [s for x in row["tool_names"] if (s := safe_id(x))]
            if "next_action" not in entry:
                entry["next_action"] = "AUTHORIZE_ENVIRONMENT_VERIFICATION"
            result[kind].append(entry)
    return result


def _knowledge(conn, project_id, iteration_id):
    if conn is None:
        return {"status": "UNKNOWN", "revision": None, "proposals": []}
    state = promotion.project_internal(conn)
    proposals = []
    for p in state["proposals"].values():
        if p["project_id"] != project_id:
            continue
        proposals.append({"proposal_id": safe_id(p["proposal_id"]), "status": safe_id(p["status"]),
                          "iteration_id": safe_id(p["iteration_id"]), "is_current_iteration": p["iteration_id"] == iteration_id,
                          "source_task": safe_id(p["source_task"]), "source_run": safe_id(p["source_run"]),
                          "created_at": safe_time(p["created_at"]), "test_only": p.get("test_only"),
                          "delta_sha256": p["delta_sha256"] if SHA.fullmatch(p["delta_sha256"]) else None})
    return {"status": "PROJECT_PROPOSALS" if proposals else "NO_PROJECT_PROPOSALS",
            "revision": state["revision"], "revision_scope": "KNOWLEDGE_STORE", "proposals": proposals}


def build_snapshot(task_conn, project_id, *, env_conn=None, knowledge_conn=None,
                   data_mode="LEDGER_SNAPSHOT", verified_conversation_refs=()):
    # Each source is internally consistent. Separate databases need not share one clock/transaction.
    with ExitStack() as stack:
        for conn in (task_conn, env_conn, knowledge_conn):
            stack.enter_context(_read_transaction(conn))
        return _build_snapshot(task_conn, project_id, env_conn=env_conn, knowledge_conn=knowledge_conn,
                               data_mode=data_mode, verified_conversation_refs=verified_conversation_refs)


def _build_snapshot(task_conn, project_id, *, env_conn, knowledge_conn,
                    data_mode, verified_conversation_refs):
    if data_mode not in MODES:
        raise ValueError("BAD_DATA_MODE")
    state = ledger.project(task_conn, project_id)
    if len(state["projects"]) != 1:
        raise ValueError("UNKNOWN_PROJECT")
    it = state["projects"][0]["current_iteration"]
    iteration = next((x for x in state["iterations"] if x["iteration_id"] == it), None)
    iteration_status = iteration["status"] if iteration else "UNKNOWN"
    active = iteration_status == "ACTIVE"
    by_id = {t["task_id"]: t for t in state["tasks"]}
    current = [_task_view(t, by_id, active, verified_conversation_refs)
               for t in state["tasks"] if t["is_current_iteration"]]
    stages, assigned = [], set()
    for stage_id, title, workstreams in STAGES:
        tasks = [t for t in current if t["workstream"] in workstreams]
        assigned.update(t["task_id"] for t in tasks)
        counts = {status: sum(t["status"] == status for t in tasks)
                  for status in sorted({t["status"] for t in tasks})}
        stages.append({"id": stage_id, "title": title, "status": _stage_status(tasks, active),
                       "tasks": tasks, "counts": counts,
                       "observed_at": max((t["observed_at"] for t in tasks if t["observed_at"]), default=None)})
    return {"schema": "workbench-snapshot/1", "generated_at": iso_now(), "project_id": project_id,
            "iteration_id": it, "iteration_status": iteration_status, "data_mode": data_mode,
            "agent_presence": "UNKNOWN",
            "ledger_revision": task_conn.execute("SELECT MAX(seq) FROM events WHERE project_id=?", (project_id,)).fetchone()[0],
            "stages": stages, "unmapped_tasks": [t for t in current if t["task_id"] not in assigned],
            "historical_task_count": len(state["tasks"]) - len(current),
            "environment": _environment(env_conn), "knowledge": _knowledge(knowledge_conn, project_id, it),
            "discovery": {"status": "AUTHORIZATION_REQUIRED", "next_action": "ASK_AGENT_TO_DISCOVER_ENVIRONMENT",
                          "scope": ["LOCAL_SOFTWARE_PATH", "MCP_REGISTRATION", "REGISTERED_SSH_ALIAS"],
                          "automatic_execution": False}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True)
    p.add_argument("--project", required=True)
    p.add_argument("--env-db")
    p.add_argument("--knowledge-db")
    p.add_argument("--config-dir", help="Explicit controlled configuration directory")
    p.add_argument("--config-product", help="Exact graph Product ID")
    p.add_argument("--config-id", help="Exact graph Configuration ID")
    p.add_argument("--config-evidence-root", help="Explicit authorized evidence root (defaults to config-dir)")
    p.add_argument("--standard-bindings", help="Explicit typed standard binding declaration file")
    p.add_argument("--enable-pdf-preview", action="store_true", help="Allow verified candidate PDF tokens for authorized local server")
    p.add_argument("--offline", action="store_true", help="Mark a copied/archived ledger as offline")
    args = p.parse_args(argv)
    with ExitStack() as stack:
        def opening(path):
            return stack.enter_context(closing(open_readonly(path))) if path else None
        result = build_snapshot(opening(args.db), args.project,
                                env_conn=opening(args.env_db), knowledge_conn=opening(args.knowledge_db),
                                data_mode="OFFLINE_SNAPSHOT" if args.offline else "LEDGER_SNAPSHOT")
    if any((args.config_dir, args.config_product, args.config_id, args.config_evidence_root, args.standard_bindings, args.enable_pdf_preview)):
        if not all((args.config_dir, args.config_product, args.config_id)):
            p.error("config-dir, config-product and config-id must be supplied together")
        from workbench_parts import project_parts, unknown
        try:
            result["parts"] = project_parts(args.config_dir, args.config_product, args.config_id, result,
                                            evidence_root=args.config_evidence_root,
                                            bindings_path=args.standard_bindings, enable_pdf_preview=args.enable_pdf_preview)
        except (ValueError, OSError, KeyError) as exc:
            # Never include paths or content from exception text in public projection.
            reason = str(exc) if re.fullmatch(r"[A-Z_]{1,100}", str(exc)) else "CONFIGURATION_PROJECTION_UNAVAILABLE"
            result["parts"] = unknown(reason)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
