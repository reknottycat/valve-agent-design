"""Read-only UI contract: use real ledger fixtures, never invent conversation links."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "workflow"), str(ROOT / "env"), str(ROOT / "knowledge")]
import task_ledger as tl
import env_registry as env
import promotion
import workbench_projection as wp


class WorkbenchProjectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ledger_path = self.root / "tasks.sqlite"
        self.conn = tl.connect(self.ledger_path)
        self.addCleanup(self.conn.close)
        self.it = "IT-VA-20261224-01"
        tl.create_project(self.conn, "VA", "private /Users/example/secret")
        tl.create_iteration(self.conn, "VA", self.it)
        tl.activate_iteration(self.conn, self.it)

    def test_wait_reasons_from_real_ledger_not_fake_progress_or_session(self):
        a,b,c = tl.plan_iteration(self.conn, "VA", self.it, ["ENV"])
        tl.open_blocker(self.conn, "VA", "BLK-VA-001", "/private/secret", [a])
        snapshot = wp.build_snapshot(self.conn, "VA")
        self.assertEqual(snapshot["schema"], "workbench-snapshot/1")
        self.assertEqual(snapshot["data_mode"], "LEDGER_SNAPSHOT")
        self.assertEqual(snapshot["agent_presence"], "UNKNOWN")
        self.assertEqual([s["id"] for s in snapshot["stages"]],
                         ["foundation", "knowledge", "tools", "workbench", "execution_review"])
        stage = next(s for s in snapshot["stages"] if s["id"] == "tools")
        tasks = {t["task_id"]:t for t in stage["tasks"]}
        self.assertEqual(tasks[a]["wait_reasons"], [{"code":"OPEN_BLOCKER", "ref":"BLK-VA-001"}])
        self.assertIn({"code":"DEPENDENCY_NOT_DONE","ref":a}, tasks[b]["wait_reasons"])
        self.assertEqual(tasks[a]["conversation"]["status"], "UNVERIFIED")
        self.assertIsNone(tasks[a]["conversation"]["uri"])
        self.assertNotIn("/private/secret", json.dumps(snapshot))
        self.assertNotIn("/Users/example/secret", json.dumps(snapshot))

    def test_run_owner_evidence_and_explicit_bound_conversation_only(self):
        a,_,_ = tl.plan_iteration(self.conn, "VA", self.it, ["ENV"])
        tl.set_task_state(self.conn, a, "READY")
        tl.start_run(self.conn, a, "ENV_WORKER", "local-profile")
        run = a + "#R1"
        tl.link_artifact(self.conn, a, run, "ART-01", "/private/secret.bin", "a"*64)
        fixture = {"task_id":a, "run_id":run, "verified":True, "session_id":"abc-123"}
        s = wp.build_snapshot(self.conn, "VA", verified_conversation_refs=[fixture])
        task = next(x for stage in s["stages"] for x in stage["tasks"] if x["task_id"]==a)
        self.assertEqual(task["owner_role"], "ENV_WORKER")
        self.assertEqual(task["run_id"], run)
        self.assertEqual(task["evidence"], [{"artifact_id":"ART-01","sha256":"a"*64,"run_id":run}])
        self.assertEqual(task["conversation"]["session_id"], "abc-123")
        self.assertIsNone(task["conversation"]["uri"])
        self.assertNotIn("/private/secret.bin", json.dumps(s))
        fixture["run_id"] = "VA-E1-ENV-001#R2"
        s = wp.build_snapshot(self.conn, "VA", verified_conversation_refs=[fixture])
        task = next(x for stage in s["stages"] for x in stage["tasks"] if x["task_id"]==a)
        self.assertEqual(task["conversation"]["status"], "UNVERIFIED")

    def test_readonly_ui_distinguishes_environment_and_knowledge_missing(self):
        envpath = self.root / "env.sqlite"
        with closing(env.connect(envpath)) as ec:
            env.upsert_mcp(ec, "remote", "http", endpoint="https://example.invalid/private",
                           env={"KEY":"secret"})
        kpath = self.root / "knowledge.sqlite"
        with closing(promotion.connect(kpath)):
            pass
        with closing(wp.open_readonly(self.ledger_path)) as lc, closing(wp.open_readonly(envpath)) as ec, closing(wp.open_readonly(kpath)) as kc:
            snapshot = wp.build_snapshot(lc, "VA", env_conn=ec, knowledge_conn=kc,
                                         data_mode="OFFLINE_SNAPSHOT")
            self.assertEqual(snapshot["data_mode"], "OFFLINE_SNAPSHOT")
            self.assertEqual(snapshot["knowledge"]["status"], "NO_PROJECT_PROPOSALS")
            self.assertEqual(snapshot["environment"]["mcp"][0]["protocol_status"], "UNVERIFIED")
            self.assertNotIn("example.invalid", json.dumps(snapshot))
            self.assertNotIn("secret", json.dumps(snapshot))
            self.assertEqual(snapshot["discovery"]["status"], "AUTHORIZATION_REQUIRED")
            with self.assertRaises(sqlite3.OperationalError):
                lc.execute("DELETE FROM events")
        missing = self.root / "missing.sqlite"
        with self.assertRaises(sqlite3.OperationalError):
            wp.open_readonly(missing)
        self.assertFalse(missing.exists())

    def test_refresh_observes_new_events_and_keeps_native_uri_explicit(self):
        a,_,_ = tl.plan_iteration(self.conn, "VA", self.it, ["ENV"])
        before = wp.build_snapshot(self.conn, "VA")
        tl.set_task_state(self.conn, a, "READY")
        tl.start_run(self.conn, a, "ENV_WORKER", "group/gpt")
        ref = {"task_id":a,"run_id":a+"#R1","session_id":"abc-123","verified":True,
               "uri":"chatgpt-conversation://abc-123"}
        s = wp.build_snapshot(self.conn, "VA", verified_conversation_refs=[ref])
        current = next(t for stage in s["stages"] for t in stage["tasks"] if t["task_id"]==a)
        self.assertGreater(s["ledger_revision"], before["ledger_revision"])
        self.assertEqual(current["model"], "group/gpt")
        self.assertEqual(current["conversation"]["uri"], ref["uri"])
        ref["uri"] = "chatgpt-conversation://abc-123?token=private"
        s = wp.build_snapshot(self.conn, "VA", verified_conversation_refs=[ref])
        current = next(t for stage in s["stages"] for t in stage["tasks"] if t["task_id"]==a)
        self.assertIsNone(current["conversation"]["uri"])
        self.assertNotIn("token=private", json.dumps(s))
        self.assertFalse(self.conn.in_transaction)

    def test_knowledge_projection_is_project_scoped_and_omits_raw_source(self):
        from test_knowledge_promotion import KnowledgePromotionTests
        fixture = KnowledgePromotionTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.propose(fixture.delta())
        fixture.propose(fixture.delta(delta_id="KD-VA-20261224-001",
                                     project_id="VA", iteration_id=self.it,
                                     source_task="VA-E2-REQ-001", source_run="VA-E2-REQ-001#R1"))
        s = wp.build_snapshot(self.conn, "VA", knowledge_conn=fixture.conn)
        self.assertEqual(s["knowledge"]["status"], "PROJECT_PROPOSALS")
        self.assertEqual(len(s["knowledge"]["proposals"]), 1)
        self.assertEqual(s["knowledge"]["proposals"][0]["source_task"], "VA-E2-REQ-001")
        self.assertIs(s["knowledge"]["proposals"][0]["test_only"], True)
        self.assertNotIn("evidence/pack-01.md", json.dumps(s))
        self.assertNotIn("synthetic pack one", json.dumps(s))

    def test_iteration_switch_does_not_show_old_run_as_current(self):
        a,_,_ = tl.plan_iteration(self.conn, "VA", self.it, ["ENV"])
        tl.set_task_state(self.conn, a, "READY")
        tl.start_run(self.conn, a, "ENV_WORKER", "local")
        tl.create_iteration(self.conn, "VA", "IT-VA-20261225-01")
        tl.activate_iteration(self.conn, "IT-VA-20261225-01")
        s = wp.build_snapshot(self.conn, "VA")
        self.assertEqual(s["historical_task_count"], 3)
        self.assertFalse(any(stage["tasks"] for stage in s["stages"]))
        self.assertEqual(s["environment"]["status"], "UNKNOWN")
        self.assertEqual(s["knowledge"]["status"], "UNKNOWN")

if __name__ == "__main__":
    unittest.main()
