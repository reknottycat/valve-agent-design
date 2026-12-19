"""One open issue must become one accountable action. No dispatch, no product claim."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import next_action as na


def issue(code, **kw):
    row = {"id": code, "title": "t " + code, "level": "P0", "task": "J", "returnTo": "D",
           "owner": "B 工艺", "cause": "同一根因", "impact": "装夹,余料",
           "before": "旧值", "blocker": "缺同版实测", "next": "按原问题号改版",
           "accept": "独立复审签认"}
    row.update(kw)
    return row


def state(**kw):
    row = {"state": "REDESIGN", "action": "按原问题号改版并交回新版本", "owner": "B 工艺",
           "depends": "-", "node": "装夹", "event": "E010", "budget": "-",
           "resume_if": "新版本与原反例复查交回", "dispatch": "YES"}
    row.update(kw)
    return row


class PlanTests(unittest.TestCase):
    def test_one_action_per_issue_and_root_cause_merge(self):
        outcome = {"issues": {"A": state(), "B": state()}, "decision": "D1",
                   "input_sha": "sha1", "criteria": "c1"}
        issues = {"A": issue("A"), "B": issue("B", cause="另一根因", owner="C 图样")}
        rows = na.plan_next(outcome, issues)
        self.assertEqual([r["issue"] for r in rows], ["A", "B"])
        self.assertTrue(all(r["decision"] == "D1" for r in rows))
        self.assertEqual(rows[0]["scope"], "装夹,余料")
        self.assertEqual(rows[0]["expected"], "按原问题号改版")
        self.assertEqual(rows[0]["accept_ref"], "独立复审签认")

    def test_same_cause_and_owner_merge_and_keep_every_issue_number(self):
        outcome = {"issues": {"A": state(), "B": state()}, "decision": "D1",
                   "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A"), "B": issue("B")})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["issue"], "A,B")
        self.assertIn("B", rows[0]["issue"])

    def test_missing_owner_is_visible(self):
        outcome = {"issues": {"A": state(owner="-")}, "decision": "D1",
                   "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A", owner="-")})
        self.assertEqual(rows[0]["owner"], "-")
        self.assertIn("NO_OWNER", rows[0]["_flags"])

    def test_unowned_action_is_pickable_without_owner_conflict(self):
        outcome = {"issues": {"A": state(owner="-")}, "decision": "D1",
                   "input_sha": "sha1", "criteria": "c1"}
        issues = {"A": issue("A", owner="-")}
        rows = na.plan_next(outcome, issues)
        key = rows[0]["_key"]
        receipts = {key: {"key": key, "state": "CLAIMED", "owner": "主线代领",
                          "input_sha": "sha1"}}
        again = na.plan_next(outcome, issues, receipts=receipts)
        self.assertIn("IN_FLIGHT", again[0]["_flags"])
        self.assertNotIn("OWNER_CONFLICT", again[0]["_flags"])

    def test_owned_action_held_by_another_owner_is_flagged(self):
        outcome = {"issues": {"A": state()}, "decision": "D1",
                   "input_sha": "sha1", "criteria": "c1"}
        issues = {"A": issue("A")}
        rows = na.plan_next(outcome, issues)
        key = rows[0]["_key"]
        receipts = {key: {"key": key, "state": "CLAIMED", "owner": "C 图样",
                          "input_sha": "sha1"}}
        again = na.plan_next(outcome, issues, receipts=receipts)
        self.assertIn("OWNER_CONFLICT", again[0]["_flags"])

    def test_waiting_item_is_never_dispatched(self):
        outcome = {"issues": {"A": state(state="WAIT_REVIEW", dispatch="NO",
                                         action="等待独立复审并交回裁决")},
                   "decision": "D1", "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A")})
        self.assertEqual(rows[0]["_dispatch"], "NO")
        self.assertIn("WAIT_ONLY", rows[0]["_flags"])

    def test_blocked_item_keeps_the_gap_visible(self):
        outcome = {"issues": {"A": state(state="BLOCKED", dispatch="NO")},
                   "decision": "D1", "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A")})
        self.assertEqual(rows[0]["_state"], "BLOCKED")
        self.assertIn("BLOCKED", rows[0]["_flags"])

    def test_key_changes_with_the_input_and_the_plan_is_repeatable(self):
        outcome = {"issues": {"A": state()}, "decision": "D1", "input_sha": "sha1",
                   "criteria": "c1"}
        issues = {"A": issue("A")}
        first = na.plan_next(outcome, issues)
        again = na.plan_next(outcome, issues)
        self.assertEqual([r["_key"] for r in first], [r["_key"] for r in again])
        moved = na.plan_next(dict(outcome, input_sha="sha2"), issues)
        self.assertNotEqual(first[0]["_key"], moved[0]["_key"])

    def test_in_flight_receipt_is_not_a_second_dispatch(self):
        outcome = {"issues": {"A": state()}, "decision": "D1", "input_sha": "sha1",
                   "criteria": "c1"}
        issues = {"A": issue("A")}
        key = na.plan_next(outcome, issues)[0]["_key"]
        receipts = {key: {"key": key, "attempt": "1", "owner": "B 工艺", "dispatch": "-",
                          "receipt": "-", "input_sha": "sha1", "artifact": "-",
                          "artifact_sha": "-", "measure": "-", "exit_code": "-",
                          "state": "CLAIMED", "reason": "-", "when": "2026-01-01T00:00:00+00:00"}}
        rows = na.plan_next(outcome, issues, receipts=receipts)
        self.assertIn("IN_FLIGHT", rows[0]["_flags"])
        self.assertEqual(rows[0]["_dispatch"], "YES")

    def test_stale_receipt_of_an_older_input_is_visible(self):
        outcome = {"issues": {"A": state()}, "decision": "D1", "input_sha": "sha2",
                   "criteria": "c1"}
        issues = {"A": issue("A")}
        old = na.action_key("A", "E010", "D1", "装夹", "sha1", "c1", "按原问题号改版并交回新版本")
        receipts = {old: {"key": old, "attempt": "1", "owner": "B 工艺", "dispatch": "d",
                          "receipt": "r", "input_sha": "sha1", "artifact": "-",
                          "artifact_sha": "-", "measure": "-", "exit_code": "-",
                          "state": "DISPATCHED", "reason": "A", "when": "2026-01-01T00:00:00+00:00"}}
        rows = na.plan_next(outcome, issues, receipts=receipts)
        self.assertIn("STALE_RECEIPT", rows[0]["_flags"])


    def test_waiting_sibling_can_never_ride_along_with_a_return(self):
        outcome = {"issues": {"A": state(state="WAIT_REVIEW", dispatch="NO"),
                              "B": state(state="REDESIGN", dispatch="YES")},
                   "decision": "D1", "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A"), "B": issue("B")})
        # Combining RETURN and SUBMIT previously let the waiting item ride along.
        by_id = {r["issue"]: r for r in rows}
        self.assertEqual(set(by_id), {"A", "B"})
        self.assertEqual(by_id["A"]["_dispatch"], "NO")
        self.assertEqual(by_id["B"]["_dispatch"], "YES")

    def test_older_input_receipt_shows_a_version_conflict(self):
        outcome = {"issues": {"A": state()}, "decision": "D1", "input_sha": "sha2",
                   "criteria": "c1"}
        issues = {"A": issue("A")}
        old = na.action_key("A", "E010", "D1", "装夹", "sha1", "c1", "按原问题号改版并交回新版本")
        receipts = {old: {"key": old, "attempt": "1", "owner": "B 工艺", "dispatch": "d",
                          "receipt": "r", "input_sha": "sha1", "artifact": "-",
                          "artifact_sha": "-", "measure": "-", "exit_code": "-",
                          "state": "DISPATCHED", "reason": "旧输入", "when": "2026-01-01T00:00:00+00:00"}}
        rows = na.plan_next(outcome, issues, receipts=receipts)
        self.assertIn("VERSION_CONFLICT", rows[0]["_flags"])
        self.assertIn("STALE_RECEIPT", rows[0]["_flags"])

    def test_key_keeps_the_issue_numbers_readable(self):
        key = na.action_key("ER-B01,ER-TRACE", "E022", "D1", "装夹", "sha1", "c1", "改版")
        self.assertTrue(key.startswith("ER-B01+ER-TRACE-"))
        self.assertEqual(na.key_issues(key), ["ER-B01", "ER-TRACE"])

    def test_a_sent_action_is_not_sent_again_and_a_returned_one_is_not_resent(self):
        ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
        ledger, _, _ = na.dispatch(ledger, "k1", "B 工艺", "task-9", "receipt-9", "sha1",
                                   "2026-01-02T00:00:00+00:00")
        with self.assertRaisesRegex(ValueError, "ALREADY_DISPATCHED"):
            na.dispatch(ledger, "k1", "B 工艺", "task-10", "receipt-10", "sha1",
                        "2026-01-03T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            artefact = Path(tmp) / "result.txt"
            artefact.write_text("done")
            ledger, row, _ = na.returned(ledger, "k1", "B 工艺", str(artefact), "-", 0,
                                         "2026-01-03T00:00:00+00:00")
            with self.assertRaisesRegex(ValueError, "ACTION_ALREADY_RETURNED"):
                na.dispatch(ledger, "k1", "B 工艺", "task-11", "receipt-11", "sha1",
                            "2026-01-04T00:00:00+00:00")

    def test_a_blocked_member_stops_the_merged_action(self):
        outcome = {"issues": {"A": state(state="REDESIGN", dispatch="YES",
                                         flags="MISSING_ACCEPT"),
                              "B": state(state="REDESIGN", dispatch="YES")},
                   "decision": "D1", "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A"), "B": issue("B")})
        self.assertEqual(rows[0]["_dispatch"], "NO")
        self.assertIn("A:MISSING_ACCEPT", rows[0]["_flags"])

    def test_a_provisional_marker_is_not_the_hard_block_of_the_review_path(self):
        outcome = {"issues": {"A": state(state="REDESIGN", dispatch="YES",
                                         flags="MISSING_ACCEPT_PROVISIONAL")},
                   "decision": "D1", "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A")})
        tokens = rows[0]["_flags"].split(",")
        self.assertIn("A:MISSING_ACCEPT_PROVISIONAL", tokens)
        # The hard block of the review path is an exact token, not a prefix.
        self.assertNotIn("A:MISSING_ACCEPT", tokens)
        self.assertEqual(rows[0]["_dispatch"], "YES")
        # The token is read after the last colon, so a longer word is never
        # shortened into the hard block.
        self.assertEqual(na.flag_token("A:MISSING_ACCEPT_PROVISIONAL"),
                         "MISSING_ACCEPT_PROVISIONAL")
        self.assertEqual(na.flag_token("A:MISSING_ACCEPT"), "MISSING_ACCEPT")

    def test_the_owner_comes_from_the_member_that_drives_the_action(self):
        outcome = {"issues": {"A": state(state="WAIT_REVIEW", dispatch="NO",
                                         owner="内部交叉预查"),
                              "B": state(state="REDESIGN", dispatch="YES", owner="B 工艺")},
                   "decision": "D1", "input_sha": "sha1", "criteria": "c1"}
        rows = na.plan_next(outcome, {"A": issue("A"), "B": issue("B")})
        by_id = {r["issue"]: r for r in rows}
        self.assertEqual(by_id["B"]["owner"], "B 工艺")
        self.assertEqual(by_id["A"]["owner"], "内部交叉预查")

class ReceiptTests(unittest.TestCase):
    def test_two_claimers_and_the_same_owner(self):
        ledger, row, mode = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
        self.assertEqual(mode, "CLAIMED")
        self.assertEqual(row["attempt"], "1")
        with self.assertRaisesRegex(ValueError, "RESOURCE_CLAIMED"):
            na.claim(ledger, "k1", "C 图样", "2026-01-02T00:00:00+00:00")
        ledger, row, mode = na.claim(ledger, "k1", "B 工艺", "2026-01-02T00:00:00+00:00")
        self.assertEqual(mode, "RESUME")
        self.assertEqual(row["attempt"], "1")

    def test_dispatch_needs_both_receipts(self):
        ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
        with self.assertRaisesRegex(ValueError, "NO_DISPATCH_RECEIPT"):
            na.dispatch(ledger, "k1", "B 工艺", "task-9", "", "sha1", "2026-01-02T00:00:00+00:00")
        ledger, row, mode = na.dispatch(ledger, "k1", "B 工艺", "task-9", "receipt-9", "sha1",
                                        "2026-01-02T00:00:00+00:00")
        self.assertEqual(mode, "DISPATCHED")
        self.assertEqual(row["dispatch"], "task-9")

    def test_disconnect_after_dispatch_resumes_the_same_attempt(self):
        ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
        ledger, _, _ = na.dispatch(ledger, "k1", "B 工艺", "task-9", "receipt-9", "sha1",
                                   "2026-01-02T00:00:00+00:00")
        ledger, row, mode = na.claim(ledger, "k1", "B 工艺", "2026-01-03T00:00:00+00:00")
        self.assertEqual(mode, "RESUME")
        self.assertEqual(row["attempt"], "1")
        with self.assertRaisesRegex(ValueError, "NOT_REOPENABLE"):
            na.reopen(ledger, "k1", "B 工艺", "2026-01-03T00:00:00+00:00", "失联")

    def test_failed_attempt_keeps_the_key_and_raises_the_attempt(self):
        ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
        ledger, _, _ = na.failed(ledger, "k1", "B 工艺", "窗口未接单",
                                 "2026-01-02T00:00:00+00:00")
        ledger, row, mode = na.reopen(ledger, "k1", "B 工艺", "2026-01-03T00:00:00+00:00", "重派")
        self.assertEqual(mode, "REOPENED")
        self.assertEqual(row["attempt"], "2")
        self.assertEqual(row["key"], "k1")

    def test_return_needs_a_dispatch_and_a_real_artefact(self):
        ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            artefact = Path(tmp) / "result.txt"
            artefact.write_text("0.010 mm")
            with self.assertRaisesRegex(ValueError, "NOT_RETURNABLE"):
                na.returned(ledger, "k1", "B 工艺", str(artefact), "0.010 mm", 0,
                            "2026-01-02T00:00:00+00:00")
        ledger, _, _ = na.dispatch(ledger, "k1", "B 工艺", "task-9", "receipt-9", "sha1",
                                   "2026-01-02T00:00:00+00:00")
        with self.assertRaisesRegex(ValueError, "NO_ARTEFACT"):
            na.returned(ledger, "k1", "B 工艺", "/nonexistent/file", "0.010 mm", 0,
                        "2026-01-02T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            artefact = Path(tmp) / "result.txt"
            artefact.write_text("0.010 mm")
            ledger, row, mode = na.returned(ledger, "k1", "B 工艺", str(artefact),
                                            "0.010 mm", 0, "2026-01-02T00:00:00+00:00")
            self.assertEqual(mode, "RETURNED")
            self.assertEqual(row["artifact_sha"], na.file_digest(artefact))
        with self.assertRaisesRegex(ValueError, "ACTION_ALREADY_RETURNED"):
            na.claim(ledger, "k1", "B 工艺", "2026-01-03T00:00:00+00:00")

    def test_ledger_round_trip_is_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "action-receipts.tsv"
            ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
            na.write_receipts(path, ledger)
            self.assertEqual(list(na.read_receipts(path)), ["k1"])
            body = path.read_text()
            path.write_text(body + body.splitlines()[-1] + "\n")
            with self.assertRaisesRegex(ValueError, "duplicate receipt"):
                na.read_receipts(path)


    def test_free_text_in_a_reason_survives_the_strict_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "action-receipts.tsv"
            ledger, _, _ = na.claim({}, "k1", "B 工艺", "2026-01-01T00:00:00+00:00")
            ledger, _, _ = na.failed(ledger, "k1", "B 工艺",
                                     "  派工\t说明\n第二行  ", "2026-01-02T00:00:00+00:00")
            na.write_receipts(path, ledger)
            back = na.read_receipts(path)
            self.assertEqual(back["k1"]["reason"], "派工 说明 第二行")
            self.assertEqual(back["k1"]["state"], "FAILED")

    def test_the_plan_view_and_the_receipt_ledger_clean_alike(self):
        text = " 派工\t说明\n第二行 "
        with tempfile.TemporaryDirectory() as tmp:
            actions = Path(tmp) / "next-actions.tsv"
            receipts = Path(tmp) / "action-receipts.tsv"
            row = dict(zip(na.ACTIONS, ["A", "E1", "D1", "装夹", "sha1", "装夹", text,
                                        "B 工艺", "-", "D1", "-", "-", "-", "-"]))
            na.write_actions(actions, [row])
            self.assertIn("派工 说明 第二行", actions.read_text())
            ledger = {"k1": {"key": "k1", "attempt": "1", "owner": "B 工艺", "dispatch": "-",
                             "receipt": "-", "input_sha": "-", "artifact": "-",
                             "artifact_sha": "-", "measure": "-", "exit_code": "-",
                             "state": "FAILED", "reason": text,
                             "when": "2026-01-02T00:00:00+00:00"}}
            na.write_receipts(receipts, ledger)
            self.assertEqual(na.read_receipts(receipts)["k1"]["reason"], "派工 说明 第二行")


if __name__ == "__main__":
    unittest.main()
