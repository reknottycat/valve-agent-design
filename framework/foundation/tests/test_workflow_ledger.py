"""Tests for the append-only task/iteration event ledger and flow projection."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "workflow"))

import task_ledger as tl


class WorkflowLedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "ledger.sqlite"
        self.conn = tl.connect(self.db)
        self.addCleanup(self.conn.close)

    def _project_and_iteration(self):
        tl.create_project(self.conn, "VA", "Synthetic valve project")
        tl.create_iteration(self.conn, "VA", "IT-VA-20261224-01", "Iteration 1")
        tl.activate_iteration(self.conn, "IT-VA-20261224-01")

    def test_plan_events_projection_and_append_only(self):
        self._project_and_iteration()
        created = tl.plan_iteration(self.conn, "VA", "IT-VA-20261224-01", ["ENV", "REQ"])
        self.assertEqual(
            created,
            [
                "VA-E1-ENV-001", "VA-E1-ENV-002", "VA-E1-ENV-003",
                "VA-E2-REQ-001", "VA-E2-REQ-002", "VA-E2-REQ-003",
            ],
        )
        state = tl.project(self.conn, "VA")
        self.assertEqual(state["projects"][0]["current_iteration"], "IT-VA-20261224-01")
        self.assertEqual(len(state["tasks"]), 6)
        tasks = {t["task_id"]: t for t in state["tasks"]}
        self.assertEqual(tasks["VA-E1-ENV-002"]["depends_on"], ["VA-E1-ENV-001"])
        self.assertEqual(tasks["VA-E2-REQ-001"]["phase"], "E2")
        self.assertEqual(len(state["flow"]["nodes"]), 6)
        self.assertEqual(len(state["flow"]["edges"]), 4)
        self.assertTrue(all(t["is_current_iteration"] for t in state["tasks"]))

        tl.set_task_state(self.conn, "VA-E1-ENV-001", "READY", "approved to run")
        tl.start_run(self.conn, "VA-E1-ENV-001", "ENV_WORKER", "economy-profile")
        tl.finish_run(
            self.conn, "VA-E1-ENV-001", "VA-E1-ENV-001#R1", "SUCCESS",
            summary="probe done", receipt_sha="a" * 64,
        )
        tl.link_artifact(
            self.conn, "VA-E1-ENV-001", "VA-E1-ENV-001#R1",
            "ART-001", "probe.json", "b" * 64, "probe",
        )
        tl.set_task_state(self.conn, "VA-E1-ENV-001", "DONE", "accepted")
        state = tl.project(self.conn, "VA")
        task = next(t for t in state["tasks"] if t["task_id"] == "VA-E1-ENV-001")
        self.assertEqual(task["state"], "DONE")
        self.assertEqual(task["latest_run"]["verdict"], "SUCCESS")
        self.assertEqual(task["artifacts"][0]["artifact_id"], "ART-001")
        history = tl.load_events(self.conn, task_id="VA-E1-ENV-001")
        self.assertEqual(history[0]["event_type"], "TASK_CREATED")
        self.assertTrue(any(e["event_type"] == "RUN_STARTED" for e in history))

        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE events SET event_type='TAMPER' WHERE seq=1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM events WHERE seq=1")

    def test_iteration_history_and_blockers(self):
        self._project_and_iteration()
        tl.plan_iteration(self.conn, "VA", "IT-VA-20261224-01", ["ENV"])
        tl.create_iteration(self.conn, "VA", "IT-VA-20261225-01", "Iteration 2")
        tl.activate_iteration(self.conn, "IT-VA-20261225-01")
        state = tl.project(self.conn, "VA")
        iters = {i["iteration_id"]: i for i in state["iterations"]}
        self.assertEqual(iters["IT-VA-20261224-01"]["status"], "SUPERSEDED")
        self.assertEqual(iters["IT-VA-20261225-01"]["status"], "ACTIVE")
        self.assertEqual(state["projects"][0]["current_iteration"], "IT-VA-20261225-01")
        old = next(t for t in state["tasks"] if t["task_id"] == "VA-E1-ENV-001")
        self.assertFalse(old["is_current_iteration"])

        tl.open_blocker(self.conn, "VA", "BLK-VA-001", "missing environment probe", ["VA-E1-ENV-001"])
        state = tl.project(self.conn, "VA")
        self.assertEqual(state["blockers"][0]["status"], "OPEN")
        self.assertEqual(state["tasks"][0]["blockers_open"], ["BLK-VA-001"])
        tl.close_blocker(self.conn, "BLK-VA-001", "probe supplied")
        state = tl.project(self.conn, "VA")
        self.assertEqual(state["blockers"][0]["status"], "CLOSED")
        self.assertEqual(state["tasks"][0]["blockers_open"], [])

    def test_ids_and_state_transitions_are_checked(self):
        with self.assertRaises(ValueError):
            tl.create_project(self.conn, "bad-id")
        self._project_and_iteration()
        with self.assertRaises(ValueError):
            tl.create_task(
                self.conn, "VA", "IT-VA-20261224-01", "BAD-TASK",
                "title", "ENV",
            )
        tl.create_task(
            self.conn, "VA", "IT-VA-20261224-01", "VA-E1-ENV-001",
            "Inventory", "ENV", initial_state="BACKLOG",
        )
        with self.assertRaises(ValueError):
            tl.set_task_state(self.conn, "VA-E1-ENV-001", "DONE", "skip")
        tl.set_task_state(self.conn, "VA-E1-ENV-001", "READY")
        with self.assertRaises(ValueError):
            tl.start_run(self.conn, "VA-E1-ENV-001", "ENV_WORKER", "m")
            tl.start_run(self.conn, "VA-E1-ENV-001", "ENV_WORKER", "m")

    def test_projection_writes_valid_json(self):
        self._project_and_iteration()
        tl.create_task(
            self.conn, "VA", "IT-VA-20261224-01", "VA-E1-KB-001",
            "Scope knowledge base", "KB", initial_state="READY",
        )
        out = self.db.with_suffix(".json")
        tl.write_json(tl.project(self.conn, "VA"), out)
        loaded = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(loaded["tasks"][0]["task_id"], "VA-E1-KB-001")
        self.assertEqual(loaded["flow"]["nodes"][0]["state"], "READY")


if __name__ == "__main__":
    unittest.main()
