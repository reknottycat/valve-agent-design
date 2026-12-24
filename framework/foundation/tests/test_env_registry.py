"""Tests for safe environment capability probes, MCP registry and command bridge."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "env"))

import command_bridge as cb
import env_registry as er


class EnvRegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "env.sqlite"
        self.conn = er.connect(self.db)
        self.addCleanup(self.conn.close)

    def test_probe_host_and_executable(self):
        host = er.probe_host()
        self.assertIn("system", host)
        self.assertIn("python", host)
        found = er.probe_executable(sys.executable, version_args=["--version"])
        self.assertTrue(found["found"])
        self.assertTrue(found["path"])
        self.assertTrue(found["version"] or found.get("returncode") is not None)
        missing = er.probe_executable("definitely-not-an-installed-command-xyz")
        self.assertFalse(missing["found"])

    def test_capability_upsert_and_list(self):
        er.record_capability(
            self.conn, "host1", "demo", "CLI", version="1.0",
            license="LICENSE_OK", status="AVAILABLE_COMMAND", notes="manual",
        )
        items = er.list_capabilities(self.conn, "host1")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "AVAILABLE_COMMAND")
        er.record_capability(
            self.conn, "host1", "demo", "CLI", version="2.0",
            license="LICENSE_OK", status="MANUAL", notes="updated",
        )
        items = er.list_capabilities(self.conn, "host1")
        self.assertEqual(items[0]["version"], "2.0")
        self.assertEqual(len(items), 1)

    def test_mcp_registry_check_and_emit(self):
        er.upsert_mcp(self.conn, "local-demo", "stdio", command=sys.executable,
                      args=["-c", "print(1)"], purpose="test")
        checked = er.check_mcp(self.conn, "local-demo")
        self.assertEqual(checked["status"], "AVAILABLE_COMMAND")
        config = er.emit_mcp_config(self.conn, ["local-demo"])
        self.assertEqual(config["mcpServers"]["local-demo"]["command"], sys.executable)
        self.assertEqual(config["mcpServers"]["local-demo"]["args"], ["-c", "print(1)"])
        er.upsert_mcp(self.conn, "missing", "stdio", command="definitely-not-an-installed-command-xyz")
        self.assertEqual(er.check_mcp(self.conn, "missing")["status"], "MISSING_COMMAND")
        with self.assertRaises(ValueError):
            er.upsert_mcp(self.conn, "bad-http", "http", endpoint="ftp://example")

    def test_command_bridge_success_timeout_and_validation(self):
        ok = cb.run_command([sys.executable, "-c", "print('ok')"], timeout=5)
        self.assertEqual(ok["returncode"], 0)
        self.assertIn("ok", ok["stdout"])
        self.assertFalse(ok["timed_out"])
        timed = cb.run_command([sys.executable, "-c", "import time; time.sleep(2)"], timeout=0.2)
        self.assertTrue(timed["timed_out"])
        self.assertIsNone(timed["returncode"])
        with self.assertRaises(ValueError):
            cb.run_command("echo unsafe")

    def test_probe_cli_dispatches_and_prints_status(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = er.main([
                "--db", str(self.db), "probe",
                "--name", "python", "--command", sys.executable, "--interface", "CLI",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("AVAILABLE_COMMAND", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
