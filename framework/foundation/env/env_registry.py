#!/usr/bin/env python3
"""Generic environment capability and MCP server registry.

Read-only probes and declarative registry only. This tool never installs
software, changes system settings, starts an industrial application or edits
Codex configuration. Installation/configuration remains an authorised action.
"""
import argparse
import json
import platform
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
    if not found and Path(command).is_file():
        found = str(Path(command).resolve())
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
        conn.execute(
            """INSERT INTO mcp_servers (name, transport, command, args_json, env_json, endpoint, purpose, status, last_result)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'UNVERIFIED', '')
            ON CONFLICT(name) DO UPDATE SET
              transport=excluded.transport, command=excluded.command, args_json=excluded.args_json,
              env_json=excluded.env_json, endpoint=excluded.endpoint, purpose=excluded.purpose,
              status='UNVERIFIED', last_result=''""",
            (name, transport, command, args_json, env_json, endpoint, purpose),
        )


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
    row = conn.execute("SELECT * FROM mcp_servers WHERE name=?", (name,)).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_MCP_SERVER")
    transport = row["transport"]
    if transport == "stdio":
        cmd = row["command"]
        found = shutil.which(cmd) or (cmd if Path(cmd).is_file() else None)
        status = "AVAILABLE_COMMAND" if found else "MISSING_COMMAND"
        result = found or "command not found"
    else:
        status = "UNVERIFIED"
        result = "endpoint not contacted by this offline checker"
    with conn:
        conn.execute(
            "UPDATE mcp_servers SET status=?, last_checked=?, last_result=? WHERE name=?",
            (status, now_iso(), result, name),
        )
    return {"name": name, "status": status, "result": result}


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
