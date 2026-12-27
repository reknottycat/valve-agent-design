"""Optional POSIX experiment against selected unmodified SoL-Studio sources."""
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest

# NVlabs/SoL-Pi 9f549646f846df9a8c51980eaf0a399c31bc58d2, src/studio/plugin
PINS = {
    "studio/common.py": "82d8f5b416a77545d62b16633fa95bcc620daac74147eb5de87d8fa3274eeca2",
    "studio/chain.py": "18495beccc793bfae7f16e67b43e4cf81c194a54fc56ae1efe89593118549381",
    "studio/engines.py": "dfc3274d3c5800bb73308be82e6197440a45ab582655bfcb81ebac014aca121d",
    "runtime/schema/studio_tools.json": "e2b772594a4097d84e5d82fdf958a66fb502cc4aa238a20cecaac6f581eb8d4b",
}


def exercise(source, root, trial):
    plugin = root / "plugin"
    for path, expected in PINS.items():
        data = (source / Path(path).name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("upstream pin mismatch: " + path)
        target = plugin / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (plugin / "studio/__init__.py").touch()
    sys.path.insert(0, str(plugin))
    from studio.chain import Chain
    from studio.engines import Engines, Resident, StudioError

    first, second = root / "B", root / "other"
    first.mkdir()
    second.mkdir()
    trial().run_case(first, "B", Chain)

    # Exercise the real manager and Resident transport, with a bounded stdio
    # double in place of the optional browser / rendering runtime.
    server = plugin / "runtime/server"
    server.mkdir()
    (server / "studio_mcp.py").write_bytes(Path(__file__).read_bytes())
    check = unittest.TestCase()
    manager = Engines()
    manager.prepare = lambda name, cancel: (plugin, {}, sys.executable)
    try:
        pid = manager.call(first, "web", {}, None)
        proc = manager.sessions["web"].proc
        check.assertEqual(pid, proc.pid)
        check.assertEqual(manager.call(first, "web", {}, None), pid)
        other = manager.call(second, "web", {}, None)
        check.assertIsNotNone(proc.poll())
        check.assertEqual(other, manager.sessions["web"].proc.pid)
        print("B reused", pid, "switch released", pid, "new", other)

        for fault, reason in (("timeout", "timed out"), ("exit", "exited"), ("rpc", "fixture")):
            manager.call(second, "web", {}, None)
            session = manager.sessions["web"]
            if fault == "timeout":  # shorten just this call's real transport deadline
                session.request = lambda method, args, timeout, cancel: Resident.request(
                    session, method, args, .1, cancel)
            try:
                with check.assertRaisesRegex(StudioError, reason):
                    manager.call(second, "web", {"code": fault}, None)
            except PermissionError as error:
                # Darwin may deny killpg after EOF from the already exited double.
                # Keep that upstream failure visible. Only reap our exact child.
                if sys.platform != "darwin" or fault != "exit" or error.errno != 1:
                    raise
                check.assertIsInstance(error.__context__, StudioError)
                check.assertIn("exited", str(error.__context__))
                check.assertEqual(session.proc.wait(timeout=1), 7)
                session.proc.stdin.close()
                session.proc.stdout.close()
                print("B exit", session.proc.pid, "UPSTREAM_CLEANUP_EPERM caller reaped exit=7")
                continue
            if fault == "rpc":
                check.assertIsNone(session.proc.poll())  # upstream retains RPC errors
                manager.close()  # required caller policy
            check.assertIsNotNone(session.proc.poll())
            print("B", fault, session.proc.pid, "released",
                  "by caller" if fault == "rpc" else "by manager")
        manager.call(first, "web", {}, None)
        final = manager.sessions["web"].proc
    finally:
        manager.close()
    check.assertIsNotNone(final.poll())
    print("B batch close", final.pid, "released")


if __name__ == "__main__":
    import signal
    import time

    signal.alarm(10)
    if "TRIAL_CANARY" in os.environ or "STUDIO_WORKSPACE" not in os.environ:
        raise SystemExit(2)
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        code = request["params"].get("arguments", {}).get("code")
        if code == "timeout":
            time.sleep(3)
        elif code == "exit":
            raise SystemExit(7)
        reply = {"error": {"message": "fixture"}} if code == "rpc" else {"result": os.getpid()}
        print(json.dumps({"id": request["id"], **reply}), flush=True)
