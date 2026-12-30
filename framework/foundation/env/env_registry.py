#!/usr/bin/env python3
"""Generic environment capability and MCP server registry.

Read-only probes and declarative registry only. This tool never installs
software, changes system settings, starts an industrial application or edits
Codex configuration. Installation/configuration remains an authorised action.
"""
import argparse
import json
import platform
import re
import uuid
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

STATUSES = {"AVAILABLE_COMMAND", "MISSING_COMMAND", "VERSION_CHECK_FAILED", "UNVERIFIED", "BLOCKED", "MANUAL"}
TRANSPORTS = {"stdio", "http", "sse"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS capabilities (
    host TEXT NOT NULL,
    name TEXT NOT NULL,
    interface TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    probe_command TEXT NOT NULL DEFAULT '',
    probe_output TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (host, name, interface)
);
CREATE TABLE IF NOT EXISTS mcp_servers (
    name TEXT PRIMARY KEY,
    transport TEXT NOT NULL,
    command TEXT NOT NULL DEFAULT '',
    args_json TEXT NOT NULL DEFAULT '[]',
    env_json TEXT NOT NULL DEFAULT '{}',
    endpoint TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    last_checked TEXT,
    last_result TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS mcp_evidence (
    name TEXT PRIMARY KEY, binding TEXT NOT NULL, protocol_status TEXT NOT NULL,
    protocol_version TEXT NOT NULL DEFAULT '', tool_names_json TEXT NOT NULL DEFAULT '[]',
    observed_at TEXT
);
CREATE TABLE IF NOT EXISTS ssh_hosts (
    alias TEXT PRIMARY KEY, binding TEXT NOT NULL,
    connection_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    receipt_sha256 TEXT NOT NULL DEFAULT '', observed_at TEXT
);
"""


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    with conn:
        for row in conn.execute("SELECT name FROM mcp_servers WHERE name NOT IN (SELECT name FROM mcp_evidence)").fetchall():
            conn.execute("INSERT OR IGNORE INTO mcp_evidence VALUES (?, ?, 'UNVERIFIED', '', '[]', NULL)",
                         (row["name"], uuid.uuid4().hex))
    return conn


def probe_host():
    return {
        "host": platform.node() or "localhost",
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "probed_at": now_iso(),
    }


def probe_executable(command, *, version_args=None, timeout=5):
    """Locate a command; optionally run its version flag when explicitly enabled."""
    if not command or not isinstance(command, str):
        raise ValueError("BAD_COMMAND")
    found = shutil.which(command)
    result = {"command": command, "found": bool(found), "path": found or "", "version": "", "error": ""}
    if not found:
        return result
    if not version_args:
        return result
    try:
        proc = subprocess.run(
            [found, *list(version_args)],
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        result["version"] = output.splitlines()[0] if output else ""
        result["returncode"] = proc.returncode
        if proc.returncode != 0:
            result["error"] = f"VERSION_CHECK_RC_{proc.returncode}"
    except subprocess.TimeoutExpired:
        result["error"] = "VERSION_CHECK_TIMEOUT"
    except OSError as exc:
        result["error"] = f"VERSION_CHECK_ERROR: {exc}"
    return result


def record_capability(conn, host, name, interface, *, version="", license="", status="MANUAL",
                      probe_command="", probe_output="", notes=""):
    if not host or not name or not interface:
        raise ValueError("HOST_NAME_INTERFACE_REQUIRED")
    if status not in STATUSES:
        raise ValueError("BAD_CAPABILITY_STATUS")
    with conn:
        conn.execute(
            """INSERT INTO capabilities
            (host, name, interface, version, license, status, probe_command, probe_output, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(host, name, interface) DO UPDATE SET
              version=excluded.version, license=excluded.license, status=excluded.status,
              probe_command=excluded.probe_command, probe_output=excluded.probe_output,
              notes=excluded.notes, updated_at=excluded.updated_at""",
            (host, name, interface, version, license, status, probe_command, probe_output, notes, now_iso()),
        )


def list_capabilities(conn, host=None):
    if host:
        rows = conn.execute("SELECT * FROM capabilities WHERE host=? ORDER BY name, interface", (host,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM capabilities ORDER BY host, name, interface").fetchall()
    return [dict(row) for row in rows]


def upsert_mcp(conn, name, transport, *, command="", args=(), env=None, endpoint="", purpose=""):
    if not name or transport not in TRANSPORTS:
        raise ValueError("BAD_MCP_SERVER")
    if transport == "stdio" and not command:
        raise ValueError("STDIO_MCP_REQUIRES_COMMAND")
    if transport in {"http", "sse"} and not endpoint.startswith(("http://", "https://")):
        raise ValueError("HTTP_MCP_REQUIRES_URL")
    args_json = json.dumps(list(args), ensure_ascii=False)
    env_json = json.dumps(env or {}, ensure_ascii=False, sort_keys=True)
    with conn:
        changed = conn.execute(
            """INSERT INTO mcp_servers (name, transport, command, args_json, env_json, endpoint, purpose, status, last_result)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'UNVERIFIED', '')
            ON CONFLICT(name) DO UPDATE SET
              transport=excluded.transport, command=excluded.command, args_json=excluded.args_json,
              env_json=excluded.env_json, endpoint=excluded.endpoint, purpose=excluded.purpose,
              status='UNVERIFIED', last_result='', last_checked=NULL
              WHERE transport!=excluded.transport OR command!=excluded.command OR args_json!=excluded.args_json
                 OR env_json!=excluded.env_json OR endpoint!=excluded.endpoint""",
            (name, transport, command, args_json, env_json, endpoint, purpose),
        )
        if changed.rowcount == 0:
            # Idempotent registration: changing a description alone does not
            # invalidate the actual executable/transport revision.
            conn.execute("UPDATE mcp_servers SET purpose=? WHERE name=?", (purpose, name))
            return
        conn.execute("""INSERT INTO mcp_evidence VALUES (?, ?, 'UNVERIFIED', '', '[]', NULL)
                        ON CONFLICT(name) DO UPDATE SET binding=excluded.binding,
                        protocol_status='UNVERIFIED', protocol_version='', tool_names_json='[]', observed_at=NULL""",
                     (name, uuid.uuid4().hex))


def list_mcp(conn):
    rows = conn.execute("SELECT * FROM mcp_servers ORDER BY name").fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["args"] = json.loads(item.pop("args_json"))
        item["env"] = json.loads(item.pop("env_json"))
        result.append(item)
    return result


def check_mcp(conn, name):
    row = conn.execute("""SELECT m.*, e.binding,e.protocol_status FROM mcp_servers m JOIN mcp_evidence e
                          ON m.name=e.name WHERE m.name=?""", (name,)).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_MCP_SERVER")
    transport = row["transport"]
    if transport == "stdio":
        cmd = row["command"]
        found = shutil.which(cmd)
        status = "AVAILABLE_COMMAND" if found else "MISSING_COMMAND"
        result = found or "command not found"
    else:
        status = "UNVERIFIED"
        result = "endpoint not contacted by this offline checker"
    with conn:
        updated = conn.execute(
            """UPDATE mcp_servers SET status=?, last_checked=?, last_result=?
               WHERE name=? AND EXISTS
               (SELECT 1 FROM mcp_evidence WHERE name=? AND binding=?)""",
            (status, now_iso(), result, name, name, row["binding"]),
        )
        if updated.rowcount != 1:
            raise ValueError("MCP_CONFIG_CHANGED_DURING_CHECK")
        # A disappeared or replaced executable invalidates old/in-flight tool
        # evidence, even if the configured command string did not change.
        if transport == "stdio" and ((status == "MISSING_COMMAND" and
                (row["status"] != status or row["protocol_status"] != "UNVERIFIED")) or
                (row["status"] == "AVAILABLE_COMMAND" and status == row["status"]
                 and row["last_result"] != result)):
            conn.execute("""UPDATE mcp_evidence SET binding=?,protocol_status='UNVERIFIED',
                         protocol_version='',tool_names_json='[]',observed_at=NULL
                         WHERE name=? AND binding=?""", (uuid.uuid4().hex, name, row["binding"]))
    return {"name": name, "status": status, "result": result}


def mcp_readiness(conn, name):
    """Metadata-only projection: no endpoint, command args, env or raw response."""
    row = conn.execute("""SELECT m.name,m.transport,m.status,m.last_checked,e.binding,
                          e.protocol_status,e.protocol_version,e.tool_names_json,e.observed_at
                          FROM mcp_servers m JOIN mcp_evidence e ON m.name=e.name WHERE m.name=?""",
                       (name,)).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_MCP_SERVER")
    status = row["protocol_status"]
    if row["status"] == "MISSING_COMMAND":
        next_action = "CONFIGURE_EXECUTABLE_PATH"
    elif status == "TOOLS_VERIFIED":
        next_action = "REVIEW_PROFESSIONAL_CAPABILITY"
    elif status == "TOOLS_UNVERIFIED":
        next_action = "CHECK_MCP_TOOLS_PERMISSION_OR_CONNECTION"
    elif status == "INITIALIZE_FAILED":
        next_action = "CHECK_MCP_PROTOCOL_OR_CONNECTION"
    else:
        next_action = "AUTHORIZE_BOUND_MCP_CHECK"
    return {"name": name, "transport": row["transport"], "config_status": "CONFIGURED",
            "transport_status": row["status"], "transport_checked_at": row["last_checked"],
            "binding": row["binding"], "protocol_status": status,
            "protocol_version": row["protocol_version"], "tool_names": json.loads(row["tool_names_json"]),
            "observed_at": row["observed_at"], "next_action": next_action}


def verify_bound_mcp(conn, name, session, *, authorized_binding):
    """Inspect an already-bound authorized MCP adapter, never discover/connect itself.

    The caller must enforce authorization, transport timeouts and the MCP initialized
    notification. A binding identifies a registry revision, not an access credential.
    The adapter returns initialize/tools-list result objects; this function never calls tools.
    """
    binding = mcp_readiness(conn, name)["binding"]
    if authorized_binding != binding:
        raise ValueError("MCP_CHECK_NOT_AUTHORIZED")
    if session.binding != binding:
        raise ValueError("MCP_SESSION_BINDING_MISMATCH")
    status, version, names = "INITIALIZE_FAILED", "", []
    try:
        result = session.initialize()
        candidate = result["protocolVersion"]
        if not isinstance(candidate, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
            raise ValueError("INVALID_PROTOCOL_VERSION")
        if candidate not in session.supported_protocol_versions:
            raise ValueError("UNSUPPORTED_PROTOCOL_VERSION")
        if not isinstance(result["capabilities"], dict):
            raise ValueError("INVALID_CAPABILITIES")
        version = candidate
        status = "TOOLS_UNVERIFIED"
        if "tools" in result["capabilities"]:
            if not isinstance(result["capabilities"]["tools"], dict):
                raise ValueError("INVALID_TOOLS_CAPABILITY")
            # Fail closed on incomplete/invalid inventories (bounded pagination).
            cursor, seen = None, set()
            for _ in range(10):
                page = session.list_tools(cursor=cursor)
                if not isinstance(page["tools"], list):
                    raise ValueError("INVALID_TOOLS")
                for tool in page["tools"]:
                    name_value = tool["name"]
                    if not isinstance(name_value, str) or not name_value or len(name_value) > 256:
                        raise ValueError("INVALID_TOOL_NAME")
                    if name_value in names or len(names) >= 500:
                        raise ValueError("DUPLICATE_OR_EXCESS_TOOLS")
                    names.append(name_value)
                cursor = page.get("nextCursor")
                if cursor is None:
                    status = "TOOLS_VERIFIED"
                    break
                if not isinstance(cursor, str) or cursor in seen:
                    raise ValueError("INVALID_CURSOR")
                seen.add(cursor)
    except Exception:
        # Keep raw adapter error strings out of metadata projections.
        pass
    if status != "TOOLS_VERIFIED":
        names = []
    with conn:
        updated = conn.execute("""UPDATE mcp_evidence SET protocol_status=?,protocol_version=?,
                               tool_names_json=?,observed_at=? WHERE name=? AND binding=?""",
                               (status, version, json.dumps(names), now_iso(), name, binding))
        if updated.rowcount != 1:
            raise ValueError("MCP_CONFIG_CHANGED_DURING_CHECK")
    return mcp_readiness(conn, name)


def register_ssh_host(conn, alias):
    """Register a user-configured SSH alias, without reading or editing SSH config."""
    if not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", alias):
        raise ValueError("BAD_SSH_ALIAS")
    with conn:
        conn.execute("""INSERT INTO ssh_hosts VALUES (?, ?, 'UNVERIFIED', '', NULL)
                        ON CONFLICT(alias) DO UPDATE SET binding=excluded.binding,
                        connection_status='UNVERIFIED',receipt_sha256='',observed_at=NULL""",
                     (alias, uuid.uuid4().hex))


def ssh_readiness(conn, alias):
    row = conn.execute("SELECT * FROM ssh_hosts WHERE alias=?", (alias,)).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_SSH_ALIAS")
    result = dict(row)
    result["config_status"] = "ALIAS_REGISTERED"
    result["next_action"] = {
        "UNVERIFIED": "AUTHORIZE_SSH_CONNECTION_CHECK",
        "AUTHENTICATION_RECEIPT_RECORDED": "REVIEW_REMOTE_SOFTWARE_CAPABILITY",
        "CONNECTION_FAILED": "CHECK_HOST_CONNECTIVITY_OR_AUTHORIZATION"
    }[row["connection_status"]]
    return result


def record_ssh_observation(conn, alias, *, binding, authorized_binding, authenticated, receipt_sha256):
    """Record externally obtained receipt metadata, not an SSH connection attempt."""
    if binding != authorized_binding or binding != ssh_readiness(conn, alias)["binding"]:
        raise ValueError("SSH_CHECK_NOT_AUTHORIZED")
    if not isinstance(authenticated, bool) or not re.fullmatch(r"[0-9a-f]{64}", receipt_sha256 or ""):
        raise ValueError("BAD_SSH_OBSERVATION")
    status = "AUTHENTICATION_RECEIPT_RECORDED" if authenticated else "CONNECTION_FAILED"
    with conn:
        updated = conn.execute("""UPDATE ssh_hosts SET connection_status=?,receipt_sha256=?,observed_at=?
                                  WHERE alias=? AND binding=?""",
                               (status, receipt_sha256, now_iso(), alias, binding))
        if updated.rowcount != 1:
            raise ValueError("SSH_CONFIG_CHANGED_DURING_CHECK")


def environment_readiness(conn):
    """Safe project/UI projection, not a credential/configuration export."""
    software = [dict(row) for row in conn.execute(
        "SELECT host,name,interface,status,updated_at FROM capabilities ORDER BY host,name,interface")]
    for item in software:
        item["engineering_status"] = "CANDIDATE"
        item["next_action"] = {
            "MISSING_COMMAND": "CONFIGURE_EXECUTABLE_PATH",
            "VERSION_CHECK_FAILED": "CHECK_VERSION_PROBE",
            "BLOCKED": "RESOLVE_CAPABILITY_BLOCKER",
        }.get(item["status"], "OBTAIN_AUTHORIZED_SOFTWARE_OPERATION_RECEIPT")
    mcp = [mcp_readiness(conn, row["name"]) for row in conn.execute("SELECT name FROM mcp_servers ORDER BY name")]
    ssh = [ssh_readiness(conn, row["alias"]) for row in conn.execute("SELECT alias FROM ssh_hosts ORDER BY alias")]
    return {"schema": "environment-readiness/1", "mcp": mcp, "ssh": ssh, "software": software}


def emit_mcp_config(conn, names=None):
    rows = list_mcp(conn)
    if names:
        wanted = set(names)
        rows = [r for r in rows if r["name"] in wanted]
    servers = {}
    for row in rows:
        if row["transport"] == "stdio":
            servers[row["name"]] = {"command": row["command"], "args": row["args"], "env": row["env"]}
        else:
            servers[row["name"]] = {"url": row["endpoint"]}
    return {"mcpServers": servers}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    p = sub.add_parser("probe-host")
    p = sub.add_parser("probe")
    p.add_argument("--host", default=platform.node() or "localhost")
    p.add_argument("--name", required=True)
    p.add_argument("--command", required=True)
    p.add_argument("--interface", default="CLI")
    p.add_argument("--execute-version", action="store_true")
    p.add_argument("--version-arg", action="append", default=[])
    p.add_argument("--license", default="")
    p.add_argument("--notes", default="")
    p = sub.add_parser("add-capability")
    p.add_argument("--host", default=platform.node() or "localhost")
    p.add_argument("--name", required=True)
    p.add_argument("--interface", default="CLI")
    p.add_argument("--version", default="")
    p.add_argument("--license", default="")
    p.add_argument("--status", default="MANUAL", choices=sorted(STATUSES))
    p.add_argument("--notes", default="")
    p = sub.add_parser("list-capabilities")
    p.add_argument("--host")
    p = sub.add_parser("add-mcp")
    p.add_argument("--name", required=True)
    p.add_argument("--transport", required=True, choices=sorted(TRANSPORTS))
    p.add_argument("--command", default="")
    p.add_argument("--arg", action="append", default=[])
    p.add_argument("--endpoint", default="")
    p.add_argument("--purpose", default="")
    p = sub.add_parser("list-mcp")
    p = sub.add_parser("check-mcp")
    p.add_argument("--name", required=True)
    sub.add_parser("readiness")
    p = sub.add_parser("add-ssh-alias")
    p.add_argument("--alias", required=True)
    p = sub.add_parser("emit-mcp")
    p.add_argument("--name", action="append", default=[])
    args = parser.parse_args(argv)
    conn = connect(args.db)
    try:
        if args.action == "init":
            print("ENV_REGISTRY_INIT", args.db)
        elif args.action == "probe-host":
            print(json.dumps(probe_host(), ensure_ascii=False, indent=2))
        elif args.action == "probe":
            if args.host not in {platform.node() or "localhost", "localhost"}:
                raise ValueError("LOCAL_PROBE_CANNOT_VERIFY_REMOTE_HOST")
            version_args = args.version_arg if args.version_arg else (["--version"] if args.execute_version else None)
            result = probe_executable(args.command, version_args=version_args)
            status = "MISSING_COMMAND" if not result["found"] else (
                "VERSION_CHECK_FAILED" if result.get("error") else "AVAILABLE_COMMAND"
            )
            record_capability(
                conn, args.host, args.name, args.interface,
                version=result.get("version", ""), license=args.license, status=status,
                probe_command=args.command, probe_output=json.dumps(result, ensure_ascii=False),
                notes=args.notes,
            )
            print(json.dumps({**result, "status": status}, ensure_ascii=False, indent=2))
        elif args.action == "add-capability":
            record_capability(conn, args.host, args.name, args.interface, version=args.version,
                              license=args.license, status=args.status, notes=args.notes)
            print("CAPABILITY_ADDED", args.name, args.interface)
        elif args.action == "list-capabilities":
            print(json.dumps(list_capabilities(conn, args.host), ensure_ascii=False, indent=2))
        elif args.action == "add-mcp":
            upsert_mcp(conn, args.name, args.transport, command=args.command, args=args.arg,
                       endpoint=args.endpoint, purpose=args.purpose)
            print("MCP_ADDED", args.name)
        elif args.action == "list-mcp":
            print(json.dumps(list_mcp(conn), ensure_ascii=False, indent=2))
        elif args.action == "check-mcp":
            print(json.dumps(check_mcp(conn, args.name), ensure_ascii=False, indent=2))
        elif args.action == "readiness":
            print(json.dumps(environment_readiness(conn), ensure_ascii=False, indent=2))
        elif args.action == "add-ssh-alias":
            register_ssh_host(conn, args.alias)
            print(json.dumps(ssh_readiness(conn, args.alias), ensure_ascii=False, indent=2))
        elif args.action == "emit-mcp":
            print(json.dumps(emit_mcp_config(conn, args.name or None), ensure_ascii=False, indent=2))
        return 0
    except ValueError as exc:
        print(f"ENV_REGISTRY_ERROR {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
