"""Tests for the append-only task/iteration event ledger and flow projection."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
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

    def _race_run_operation(self, operation):
        enter = Barrier(2)
        stale_read = Barrier(2)
        original = tl._project_internal

        def controlled_projection(conn, project_id=None):
            state = original(conn, project_id)
            if not conn.in_transaction:
                stale_read.wait(timeout=10)
            return state

        def actor(i):
            conn = tl.connect(self.db)
            try:
                enter.wait(timeout=10)
                try:
                    return "OK", operation(conn, i)
                except ValueError as exc:
                    return "REJECTED", str(exc)
            finally:
                conn.close()

        with patch.object(tl, "_project_internal", controlled_projection):
            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(actor, range(2)))

    def test_concurrent_claim_has_one_open_run(self):
        self._project_and_iteration()
        task = "VA-E1-ENV-001"
        tl.create_task(self.conn, "VA", "IT-VA-20261224-01", task,
                       "Inventory", "ENV", initial_state="READY")
        outcomes = self._race_run_operation(
            lambda conn, i: tl.start_run(conn, task, f"WORKER_{i}", "economy-profile")
        )
        self.assertEqual([a for a, _ in outcomes].count("OK"), 1, outcomes)
        self.assertIn(("REJECTED", "RUN_ALREADY_OPEN"), outcomes)
        history = tl.load_events(self.conn, task_id=task)
        self.assertEqual([e["run_id"] for e in history if e["event_type"] == "RUN_STARTED"],
                         [task + "#R1"])

    def test_concurrent_finish_has_one_verdict(self):
        self._project_and_iteration()
        task = "VA-E1-ENV-001"
        run = task + "#R1"
        tl.create_task(self.conn, "VA", "IT-VA-20261224-01", task,
                       "Inventory", "ENV", initial_state="READY")
        tl.start_run(self.conn, task, "WORKER", "economy-profile")
        outcomes = self._race_run_operation(
            lambda conn, i: tl.finish_run(conn, task, run, ("SUCCESS", "FAIL")[i])
        )
        self.assertEqual([a for a, _ in outcomes].count("OK"), 1, outcomes)
        self.assertIn(("REJECTED", "RUN_NOT_OPEN"), outcomes)
        finishes = [e for e in tl.load_events(self.conn, task_id=task)
                    if e["event_type"] == "RUN_FINISHED"]
        self.assertEqual(len(finishes), 1)
        self.assertEqual(finishes[0]["run_id"], run)
        projected = next(t for t in tl.project(self.conn, "VA")["tasks"] if t["task_id"] == task)
        self.assertEqual(projected["state"], {"SUCCESS": "REVIEW", "FAIL": "READY"}[finishes[0]["payload"]["verdict"]])

    def test_run_transitions_roll_back_partial_event(self):
        self._project_and_iteration()
        task = "VA-E1-ENV-001"
        run = task + "#R1"
        tl.create_task(self.conn, "VA", "IT-VA-20261224-01", task,
                       "Inventory", "ENV", initial_state="READY")
        original = tl._append

        def fail_on(event_type):
            def append(conn, project_id, kind, **kwargs):
                if kind == event_type:
                    raise RuntimeError("injected second event failure")
                return original(conn, project_id, kind, **kwargs)
            return append

        before = tl.load_events(self.conn, task_id=task)
        with patch.object(tl, "_append", fail_on("RUN_STARTED")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                tl.start_run(self.conn, task, "WORKER", "economy-profile")
        self.assertEqual(tl.load_events(self.conn, task_id=task), before)
        self.assertFalse(self.conn.in_transaction)
        tl.start_run(self.conn, task, "WORKER", "economy-profile")
        before = tl.load_events(self.conn, task_id=task)
        with patch.object(tl, "_append", fail_on("TASK_STATE_CHANGED")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                tl.finish_run(self.conn, task, run, "SUCCESS")
        self.assertEqual(tl.load_events(self.conn, task_id=task), before)
        self.assertFalse(self.conn.in_transaction)
        tl.finish_run(self.conn, task, run, "SUCCESS")

    def test_run_transition_rejects_external_transaction_without_committing(self):
        self._project_and_iteration()
        task = "VA-E1-ENV-001"
        tl.create_task(self.conn, "VA", "IT-VA-20261224-01", task,
                       "Inventory", "ENV", initial_state="READY")
        self.conn.execute("BEGIN")
        try:
            with self.assertRaisesRegex(ValueError,"TRANSACTION_ALREADY_ACTIVE"):
                tl.start_run(self.conn, task, "WORKER", "economy-profile")
            self.assertTrue(self.conn.in_transaction)
        finally:
            self.conn.rollback()
        tl.start_run(self.conn, task, "WORKER", "economy-profile")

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
