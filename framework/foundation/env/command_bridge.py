#!/usr/bin/env python3
"""Bounded, shell-free command invocation with a JSON receipt.

This is a reusable worker/bridge primitive, not an installer. Callers decide
authorisation and allowlist policy; this tool does not elevate privileges.
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def run_command(argv, *, cwd=None, timeout=10.0, max_output=20000):
    if not isinstance(argv, (list, tuple)) or not argv or any(not isinstance(x, str) for x in argv):
        raise ValueError("ARGV_MUST_BE_NONEMPTY_STRING_LIST")
    started = time.monotonic()
    receipt = {
        "argv": list(argv),
        "cwd": str(cwd) if cwd else None,
        "started_at": now_iso(),
        "finished_at": None,
        "duration_s": None,
        "returncode": None,
        "timed_out": False,
        "stdout": "",
        "stderr": "",
        "error": "",
        "truncated": False,
    }
    try:
        proc = subprocess.run(
            list(argv),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        receipt["returncode"] = proc.returncode
        receipt["stdout"] = proc.stdout or ""
        receipt["stderr"] = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        receipt["timed_out"] = True
        receipt["error"] = f"TIMEOUT_{timeout}s"
        receipt["stdout"] = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        receipt["stderr"] = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
    except OSError as exc:
        receipt["error"] = f"OS_ERROR: {exc}"
    receipt["finished_at"] = now_iso()
    receipt["duration_s"] = round(time.monotonic() - started, 6)
    if max_output and (len(receipt["stdout"]) + len(receipt["stderr"]) > max_output):
        receipt["truncated"] = True
        receipt["stdout"] = receipt["stdout"][:max_output]
        receipt["stderr"] = receipt["stderr"][:max_output]
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--cwd")
    parser.add_argument("--max-output", type=int, default=20000)
    parser.add_argument("--out")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    cmd = args.command
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    try:
        receipt = run_command(cmd, cwd=args.cwd, timeout=args.timeout, max_output=args.max_output)
    except ValueError as exc:
        print(f"COMMAND_BRIDGE_ERROR {exc}", file=sys.stderr)
        return 2
    text = json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if receipt["returncode"] == 0 and not receipt["timed_out"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
