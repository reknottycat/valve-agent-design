"""Tests for safe environment capability probes, MCP registry and command bridge."""
import contextlib
import io
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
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

    def test_readiness_distinguishes_config_command_and_protocol(self):
        er.upsert_mcp(self.conn, "local", "stdio", command=sys.executable)
        r = er.mcp_readiness(self.conn, "local")
        self.assertEqual(r["protocol_status"], "UNVERIFIED")
        self.assertEqual(r["config_status"], "CONFIGURED")
        er.check_mcp(self.conn, "local")
        r = er.mcp_readiness(self.conn, "local")
        self.assertEqual(r["transport_status"], "AVAILABLE_COMMAND")
        self.assertEqual(r["protocol_status"], "UNVERIFIED")
        self.assertEqual(r["next_action"], "AUTHORIZE_BOUND_MCP_CHECK")

    def test_authorized_bound_mcp_metadata_only_and_revision_invalidation(self):
        er.upsert_mcp(self.conn, "remote", "http", endpoint="https://example.invalid/mcp",
                      env={"SECRET": "do-not-export"})
        binding = er.mcp_readiness(self.conn, "remote")["binding"]
        session = Mock(binding=binding, supported_protocol_versions={"2025-03-26"})
        session.initialize.return_value = {"protocolVersion": "2025-03-26",
                                            "capabilities": {"tools": {}}}
        session.list_tools.return_value = {"tools": [{"name": "inventory", "description": "private"}]}
        with self.assertRaisesRegex(ValueError, "MCP_CHECK_NOT_AUTHORIZED"):
            er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=None)
        session.initialize.assert_not_called()
        result = er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)
        self.assertEqual(result["protocol_status"], "TOOLS_VERIFIED")
        self.assertEqual(result["tool_names"], ["inventory"])
        self.assertNotIn("do-not-export", str(result))
        self.assertNotIn("private", str(result))
        er.upsert_mcp(self.conn, "remote", "http", endpoint="https://example.invalid/changed")
        self.assertEqual(er.mcp_readiness(self.conn, "remote")["protocol_status"], "UNVERIFIED")
        with self.assertRaisesRegex(ValueError, "MCP_CHECK_NOT_AUTHORIZED"):
            er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)

    def test_protocol_failure_does_not_claim_tools(self):
        er.upsert_mcp(self.conn, "remote", "http", endpoint="https://example.invalid/mcp")
        binding = er.mcp_readiness(self.conn, "remote")["binding"]
        session = Mock(binding=binding, supported_protocol_versions={"2025-03-26"})
        session.initialize.return_value = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}}}
        session.list_tools.side_effect = TimeoutError("possibly private endpoint")
        result = er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)
        self.assertEqual(result["protocol_status"], "TOOLS_UNVERIFIED")
        self.assertEqual(result["next_action"], "CHECK_MCP_TOOLS_PERMISSION_OR_CONNECTION")
        self.assertNotIn("possibly private", str(result))
        session.binding = "different-config"
        with self.assertRaisesRegex(ValueError, "MCP_SESSION_BINDING_MISMATCH"):
            er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)

    def test_ssh_metadata_never_runs_commands_and_software_stays_candidate(self):
        with patch.object(er.subprocess, "run") as run:
            er.register_ssh_host(self.conn, "windows-lab")
            ssh = er.ssh_readiness(self.conn, "windows-lab")
            self.assertEqual(ssh["connection_status"], "UNVERIFIED")
            self.assertEqual(ssh["next_action"], "AUTHORIZE_SSH_CONNECTION_CHECK")
            er.record_ssh_observation(self.conn, "windows-lab", binding=ssh["binding"],
                                      authorized_binding=ssh["binding"], authenticated=True,
                                      receipt_sha256="a" * 64)
            self.assertEqual(er.ssh_readiness(self.conn, "windows-lab")["connection_status"],
                             "AUTHENTICATION_RECEIPT_RECORDED")
            run.assert_not_called()
        er.record_capability(self.conn, "windows-lab", "Aspen", "MCP",
                             status="AVAILABLE_COMMAND", license="user-asserted")
        dashboard = er.environment_readiness(self.conn)
        self.assertEqual(dashboard["software"][0]["engineering_status"], "CANDIDATE")
        self.assertNotIn("user-asserted", str(dashboard))
        er.register_ssh_host(self.conn, "windows-lab")
        self.assertEqual(er.ssh_readiness(self.conn, "windows-lab")["connection_status"], "UNVERIFIED")

    def test_non_executable_file_and_remote_local_probe_are_not_available(self):
        path = self.db.with_suffix(".txt")
        path.write_text("ordinary file")
        self.assertFalse(er.probe_executable(str(path))["found"])
        er.upsert_mcp(self.conn, "file", "stdio", command=str(path))
        self.assertEqual(er.check_mcp(self.conn, "file")["status"], "MISSING_COMMAND")
        self.assertEqual(er.mcp_readiness(self.conn, "file")["next_action"], "CONFIGURE_EXECUTABLE_PATH")
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            rc = er.main(["--db", str(self.db), "probe", "--host", "remote",
                          "--name", "python", "--command", sys.executable])
        self.assertEqual(rc, 1)
        self.assertIn("LOCAL_PROBE_CANNOT_VERIFY_REMOTE_HOST", errors.getvalue())
        self.assertEqual(er.list_capabilities(self.conn, "remote"), [])

    def test_identical_registration_preserves_bound_evidence(self):
        er.upsert_mcp(self.conn, "same", "http", endpoint="https://example.invalid/mcp", purpose="one")
        before=er.mcp_readiness(self.conn,"same")["binding"]
        er.upsert_mcp(self.conn, "same", "http", endpoint="https://example.invalid/mcp", purpose="two")
        self.assertEqual(er.mcp_readiness(self.conn,"same")["binding"],before)
        self.assertEqual(er.list_mcp(self.conn)[0]["purpose"],"two")

    def test_executable_disappearance_invalidates_protocol(self):
        er.upsert_mcp(self.conn,"stdio","stdio",command="some-command")
        with patch.object(er.shutil,"which",return_value="/old/path"):
            er.check_mcp(self.conn,"stdio")
        bound=er.mcp_readiness(self.conn,"stdio")["binding"]
        session=Mock(binding=bound,supported_protocol_versions={"2025-03-26"})
        session.initialize.return_value={"protocolVersion":"2025-03-26","capabilities":{"tools":{}}}
        session.list_tools.return_value={"tools":[{"name":"inventory"}]}
        self.assertEqual(er.verify_bound_mcp(self.conn,"stdio",session,authorized_binding=bound)["protocol_status"],"TOOLS_VERIFIED")
        with patch.object(er.shutil,"which",return_value=None):
            er.check_mcp(self.conn,"stdio")
        ready=er.mcp_readiness(self.conn,"stdio")
        self.assertNotEqual(ready["binding"],bound); self.assertEqual(ready["protocol_status"],"UNVERIFIED")
        self.assertEqual(ready["next_action"],"CONFIGURE_EXECUTABLE_PATH")

    def test_paginated_inventory_must_be_complete_and_supported(self):
        er.upsert_mcp(self.conn, "remote", "http", endpoint="https://example.invalid/mcp")
        binding = er.mcp_readiness(self.conn, "remote")["binding"]
        session = Mock(binding=binding, supported_protocol_versions={"2025-03-26"})
        session.initialize.return_value = {"protocolVersion": "1900-01-01", "capabilities": {"tools": {}}}
        result = er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)
        self.assertEqual(result["protocol_status"], "INITIALIZE_FAILED")
        session.list_tools.assert_not_called()
        session.initialize.return_value["protocolVersion"] = "2025-03-26"
        session.list_tools.side_effect = [
            {"tools": [{"name": "a"}], "nextCursor": "next"},
            {"tools": [{"name": "b"}], "nextCursor": "next"}]
        result = er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)
        self.assertEqual(result["protocol_status"], "TOOLS_UNVERIFIED")
        self.assertEqual(result["tool_names"], [])
        session.list_tools.side_effect = [
            {"tools": [{"name": "a"}], "nextCursor": "next"},
            {"tools": [{"name": "b"}]}]
        result = er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)
        self.assertEqual(result["tool_names"], ["a", "b"])

    def test_updated_config_rejects_inflight_observation(self):
        er.upsert_mcp(self.conn, "remote", "http", endpoint="https://example.invalid/mcp")
        binding = er.mcp_readiness(self.conn, "remote")["binding"]
        session = Mock(binding=binding, supported_protocol_versions={"2025-03-26"})
        session.initialize.return_value = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}}}
        def change_config(cursor):
            with er.connect(self.db) as other:
                er.upsert_mcp(other, "remote", "http", endpoint="https://example.invalid/new")
            return {"tools": [{"name": "stale"}]}
        session.list_tools.side_effect = change_config
        with self.assertRaisesRegex(ValueError, "MCP_CONFIG_CHANGED_DURING_CHECK"):
            er.verify_bound_mcp(self.conn, "remote", session, authorized_binding=binding)
        self.assertEqual(er.mcp_readiness(self.conn, "remote")["protocol_status"], "UNVERIFIED")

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
