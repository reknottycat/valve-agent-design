"""Quota and receipt ledger regressions.

No network, no model, no path outside the temporary directory. The ledger is
exercised through the real research_consult entry points, so the legacy
answers and the ledger state are checked together.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "framework/tools"))
import consult_budget as budget
import research_consult as consult
import next_action

CAP = consult.CAP
LOOKUPS = consult.LOOKUPS


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Path(tmp.name)
        self.repo = self.w / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", self.repo], check=True)

    def fresh(self, name):
        """One decision: a job folder, its identity and its ledger directory."""
        folder = self.w / name
        (folder / "case").mkdir(parents=True)
        (folder / "case/main.md").write_text("case text\n")
        identity = f"decision-{name}"
        (folder / "consult.tsv").write_text(
            "mode\tstate\tkey\tversion\tround\tprevious\n"
            f"auto\tREQUESTED\t{identity}\tv1\t1\t\n")
        return folder, identity, consult.home(self.repo, identity)

    def ask(self, folder, identity, subject, version="v1", why="Seat needs a counterexample",
            changed=True):
        return consult.claim(self.repo, folder, identity, subject, version, why,
                             changed=changed)

    def reply(self, folder, identity, i, text="Consider the support direction."):
        note = self.w / f"advice-{identity}-{i}.md"
        note.write_text(text)
        return consult.operation(self.repo, folder, SimpleNamespace(
            command="reply", round=i, opinion=note, author="reader"))

    def rows(self, directory):
        return budget.read(directory)

    def state(self, directory, number):
        for row in self.rows(directory):
            if row["round"] == str(number):
                return row["state"]
        return None

    def test_the_six_receipt_states_are_named_and_separate(self):
        self.assertEqual(set(budget.RECEIPT_STATES),
                         {"NO_ORIGINAL", "SUMMARY_DRIFT", "AWAITING_PREVIOUS", "NO_NEW_BASIS",
                          "USER_DISABLED", "TOOL_UNAVAILABLE", "ANSWERED"})
        # A channel the user closed and a tool that could not be reached are
        # not the same fact, and neither of them is a return.
        self.assertEqual(budget.result_state({"status": "USER_DISABLED", "method": "model"}),
                         budget.USER_DISABLED)
        self.assertEqual(budget.result_state({"status": "BLOCKED", "method": "model"}),
                         budget.TOOL_UNAVAILABLE)
        self.assertEqual(budget.result_state({"status": "BLOCKED", "method": "public"}),
                         budget.TOOL_UNAVAILABLE)
        self.assertEqual(budget.result_state({"status": "BLOCKED", "method": "local"}),
                         budget.NO_ORIGINAL)
        self.assertEqual(budget.result_state({"status": "PASSAGE", "method": "local"}),
                         budget.ANSWERED)

    def test_a_round_that_has_not_come_back_is_waiting(self):
        folder, identity, directory = self.fresh("waiting")
        self.assertEqual(self.ask(folder, identity, "input-v1")[0], "REQUESTED")
        self.assertEqual(self.state(directory, 1), budget.AWAITING_PREVIOUS)
        self.assertEqual(self.rows(directory)[0]["decision_key"], identity)
        self.assertEqual(self.rows(directory)[0]["criteria"], budget.CRITERIA)
        self.assertEqual(self.rows(directory)[0]["excerpt_sha"], "-")

    def test_a_receipt_without_an_original_is_named(self):
        folder, identity, directory = self.fresh("no-original")
        self.ask(folder, identity, "input-v1")
        # A receipt exists, but the original it indexes is gone.
        (directory / "r1.returned").write_text("d" * 64)
        state, number, _ = self.ask(folder, identity, "issue-Seat")
        self.assertEqual((state, number), ("AWAIT_PREVIOUS", 1))
        self.assertEqual(self.state(directory, 1), budget.NO_ORIGINAL)

    def test_a_summary_that_drifted_is_named(self):
        folder, identity, directory = self.fresh("drift")
        self.ask(folder, identity, "input-v1")
        out = folder / "research-1"
        out.mkdir()
        (out / "receipt.sha256").write_text("e" * 64)
        (directory / "r1.research").write_text("f" * 64)
        (directory / "r1.returned").write_text("f" * 64)
        state, number, _ = self.ask(folder, identity, "issue-Seat")
        self.assertEqual((state, number), ("AWAIT_PREVIOUS", 1))
        self.assertEqual(self.state(directory, 1), budget.SUMMARY_DRIFT)

    def test_a_request_without_a_new_basis_is_named(self):
        folder, identity, directory = self.fresh("no-basis")
        self.ask(folder, identity, "input-v1")
        answer = consult.operation(self.repo, folder, SimpleNamespace(
            command="more", round=1, why="", issue=None, evidence=None))
        self.assertEqual(answer, "NO_NEW_BASIS")
        self.assertEqual(self.state(directory, 1), budget.NO_NEW_BASIS)

    def test_changing_the_folder_does_not_add_a_round(self):
        folder, identity, directory = self.fresh("first")
        self.assertEqual(self.ask(folder, identity, "input-v1")[0], "REQUESTED")
        before = self.rows(directory)
        other = self.w / "second"
        (other / "case").mkdir(parents=True)
        (other / "case/main.md").write_text("case text\n")
        (other / "consult.tsv").write_text(
            "mode\tstate\tkey\tversion\tround\tprevious\n"
            f"auto\tREQUESTED\t{identity}\tv1\t1\t\n")
        state, number, _ = self.ask(other, identity, "input-v1")
        self.assertEqual((state, number), ("REUSE", 1))
        self.assertEqual(len(self.rows(directory)), len(before))
        self.assertEqual(budget.limits(self.repo, identity)["rounds_used"], 1)

    def test_changing_the_file_time_does_not_add_a_round(self):
        folder, identity, directory = self.fresh("mtime")
        self.ask(folder, identity, "input-v1")
        before = self.rows(directory)
        source = folder / "case/main.md"
        source.write_text("the same text with a new time\n")
        state, number, _ = self.ask(folder, identity, "input-v1")
        self.assertEqual((state, number), ("REUSE", 1))
        self.assertEqual(len(self.rows(directory)), len(before))
        self.assertEqual(budget.limits(self.repo, identity)["rounds_used"], 1)

    def test_changing_the_model_fingerprint_does_not_add_a_round(self):
        folder, identity, directory = self.fresh("model")
        self.ask(folder, identity, "input-v1")
        before = self.rows(directory)
        fingerprint = folder / "model.txt"
        fingerprint.write_text("codex-model-a\n")
        fingerprint.write_text("codex-model-b\n")
        state, number, _ = self.ask(folder, identity, "input-v1")
        self.assertEqual((state, number), ("REUSE", 1))
        self.assertEqual(len(self.rows(directory)), len(before))
        self.assertEqual(budget.limits(self.repo, identity)["rounds_used"], 1)

    def test_a_new_action_key_does_not_start_a_new_quota(self):
        folder, identity, directory = self.fresh("action")
        self.ask(folder, identity, "input-v1")
        first = next_action.action_key("R17", "-", "decision", "Seat", "sha-one",
                                        "next-action-v1", "ask the counterexample")
        second = next_action.action_key("R17", "-", "decision", "Seat", "sha-two",
                                         "next-action-v1", "ask the counterexample")
        self.assertNotEqual(first, second)
        # The action key changed, the quota key did not: it is built from the
        # decision key and the criterion version only.
        self.assertEqual(budget.budget_key(identity), budget.budget_key(identity))
        self.assertNotIn("sha-one", budget.budget_key(identity))
        # The new input continues the same decision under the same cap.
        self.reply(folder, identity, 1)
        state, number, _ = self.ask(folder, identity, "input-v2", version="v2")
        self.assertEqual((state, number), ("REQUESTED", 2))
        limits = budget.limits(self.repo, identity)
        self.assertEqual(limits["rounds_used"], 2)
        self.assertEqual(limits["rounds_left"], CAP - 2)
        self.assertEqual({row["decision_key"] for row in self.rows(directory)}, {identity})

    def test_the_round_and_lookup_limits_are_kept(self):
        folder, identity, directory = self.fresh("limits")
        self.assertEqual(self.ask(folder, identity, "input-v1")[0], "REQUESTED")
        self.assertEqual(self.reply(folder, identity, 1), "OPINION_RECORDED")
        self.assertEqual(self.ask(folder, identity, "issue-Seat")[0], "REQUESTED")
        self.assertEqual(self.reply(folder, identity, 2), "OPINION_RECORDED")
        self.assertEqual(self.ask(folder, identity, "issue-Catch")[0], "REQUESTED")
        self.assertEqual(self.reply(folder, identity, 3), "OPINION_RECORDED")
        state, number, _ = self.ask(folder, identity, "issue-Place")
        self.assertEqual((state, number), ("ROUND_LIMIT", CAP))
        self.assertEqual(budget.limits(self.repo, identity)["rounds_used"], CAP)
        self.assertEqual(budget.limits(self.repo, identity)["rounds_left"], 0)
        self.assertIn(budget.QUOTA_EXHAUSTED,
                      [row["state"] for row in self.rows(directory)])

    def test_a_round_keeps_two_registered_lookups(self):
        folder, identity, directory = self.fresh("lookup")
        self.ask(folder, identity, "input-v1")
        for query in ("material manual a", "material manual b", "material manual c"):
            answer = consult.operation(self.repo, folder, SimpleNamespace(
                command="lookup", round=1, query=query))
        self.assertEqual(answer, "LOOKUP_LIMIT")
        self.assertEqual(budget.count_lookups(directory, 1), LOOKUPS)
        self.assertEqual(budget.limits(self.repo, identity)["lookups_left"], 0)

    def test_repeated_lookup_is_not_a_return(self):
        folder, identity, directory = self.fresh("reuse-lookup")
        self.ask(folder, identity, "input-v1")
        args = SimpleNamespace(command="lookup", round=1, query="technical manual")
        self.assertEqual(consult.operation(self.repo, folder, args), "LOOKUP_RESERVED 1/2")
        before = self.rows(directory)
        self.assertEqual(consult.operation(self.repo, folder, args), "REUSE_LOOKUP")
        self.assertEqual(self.rows(directory), before)
        self.assertEqual(self.state(directory, 1), budget.AWAITING_PREVIOUS)

    def test_disabled_handoff_cannot_invent_a_round_or_overwrite_owner(self):
        folder, identity, directory = self.fresh("disabled")
        self.ask(folder, identity, "input-v1")
        original = self.rows(directory)
        other = self.w / "other"
        other.mkdir()
        for mode, state, number in (("off", "OFF", 0), ("auto", "REUSE", 1)):
            (other / "consult.tsv").write_text(
                "mode\tstate\tkey\tversion\tround\tprevious\n"
                f"{mode}\t{state}\t{identity}\tv1\t{number}\t{folder}\n")
            self.assertEqual(consult.operation(self.repo, other, SimpleNamespace(command="lookup")),
                             "NOT_CONSULTED")
            self.assertEqual(self.rows(directory), original)

    def test_ledger_read_modify_write_is_one_critical_section(self):
        _, identity, directory = self.fresh("writers")
        original = budget.read

        def delayed(path):
            rows = original(path)
            time.sleep(.02)  # leave time for an unlocked writer to read the same snapshot
            return rows

        def put(i):
            budget.record(directory, decision_key=identity, round=i, state=budget.AWAITING_PREVIOUS)

        with patch.object(budget, "read", delayed), ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(put, range(1, 4)))
        self.assertEqual([r["round"] for r in self.rows(directory)], ["1", "2", "3"])

    def test_corruption_does_not_reset_the_shared_history(self):
        folder, identity, directory = self.fresh("broken")
        self.ask(folder, identity, "input-v1")
        ledger = directory / budget.LEDGER
        ledger.write_bytes(b"unreadable\xff")
        with self.assertRaisesRegex(ValueError, "INVALID_CONSULT_LEDGER"):
            self.ask(folder, identity, "issue-Seat")
        self.assertEqual(ledger.read_bytes(), b"unreadable\xff")
        self.assertFalse((directory / "r2.tsv").exists())

    def test_slot_loss_cannot_refund_the_round_or_its_lookups(self):
        folder, identity, directory = self.fresh("slot-loss")
        self.ask(folder, identity, "input-v1")
        lookup = SimpleNamespace(command="lookup", round=1, query="source A")
        consult.operation(self.repo, folder, lookup)
        (directory / "r1.lookup1").unlink()
        self.assertEqual(budget.limits(self.repo, identity)["lookups_left"], LOOKUPS-1)
        with self.assertRaisesRegex(ValueError, "MISSING_CONSULT_SLOT"):
            consult.operation(self.repo, folder, lookup)
        (directory / "r1.tsv").unlink()
        self.assertEqual(budget.limits(self.repo, identity)["rounds_left"], CAP-1)
        with self.assertRaisesRegex(ValueError, "MISSING_CONSULT_SLOT"):
            self.ask(folder, identity, "input-v2", version="v2")
        self.assertFalse((directory / "r1.tsv").exists())

    def test_old_revision_cannot_accept_more_work_or_cover_new_issue_by_id(self):
        folder, identity, directory = self.fresh("revisions")
        other = self.w / "updated"
        other.mkdir()
        self.ask(folder, identity, "input-v1")
        self.reply(folder, identity, 1)
        self.ask(folder, identity, "issue-Seat")
        self.reply(folder, identity, 2)
        self.assertEqual(self.ask(other, identity, "input-v2", "v2")[0], "REQUESTED")
        self.assertEqual(self.ask(other, identity, "issue-Seat", "v2")[0], "ROUND_LIMIT")
        self.assertEqual(len(self.rows(directory)), CAP)

    def test_stale_folder_cannot_reserve_a_followup_on_a_newer_input(self):
        folder, identity, directory = self.fresh("stale")
        new = self.w / "newer"
        new.mkdir()
        (new/"consult.tsv").write_text(
            "mode\tstate\tkey\tversion\tround\tprevious\n"
            f"auto\tREQUESTED\t{identity}\tv2\t2\t\n")
        self.ask(folder, identity, "input-v1")
        self.reply(folder, identity, 1)
        self.ask(new, identity, "input-v2", "v2")
        self.reply(new, identity, 2)
        self.assertEqual(self.ask(folder, identity, "issue-Seat")[0], "NOT_ROUND_OWNER")
        self.assertFalse((directory/"r3.tsv").exists())

    def test_the_ledger_sits_next_to_the_round_markers(self):
        folder, identity, directory = self.fresh("place")
        self.ask(folder, identity, "input-v1")
        self.assertTrue((directory / "r1.tsv").is_file())
        self.assertTrue((directory / "consult-budget.tsv").is_file())
        self.assertEqual(directory.parent.name, "wf001-consult")
        self.assertEqual(directory.parent.parent.name, ".git")


    def sealed(self, folder):
        """Seal a question list, so a case knows which trade-offs it has."""
        case = folder / "case"
        (case / "tasks.tsv").write_text(
            "id\tpriority\tcondition\tobservation\texpected\topposite\tdecision\n"
            "Seat\tP0\t双向支承\t查两座反力符号\t左端需向下约束轴\t结构不能提供该反力\t重建边界\n"
            "Catch\tP0\t备用托轮存在间隙\t比较挠度与冷态间隙\t间隙小于挠度\t托轮不接触\t撤回分载\n")
        manifest = case / "first.sha256"
        manifest.write_text(f"{budget.digest((case / 'tasks.tsv').read_bytes())}  tasks.tsv\n")
        (folder / "first.pin").write_text(budget.digest(manifest.read_bytes()) + "\n")

    def test_a_request_that_names_a_trade_off_is_credited(self):
        folder, identity, directory = self.fresh("impact")
        self.sealed(folder)
        self.ask(folder, identity, "input-v1")
        self.reply(folder, identity, 1)
        answer = consult.operation(self.repo, folder, SimpleNamespace(
            command="more", round=1, why="确认上拔后支点是否有效", issue="Seat", evidence=None))
        self.assertEqual(answer, "REQUESTED 2")
        row = [r for r in budget.read(directory) if r["round"] == "2"][0]
        self.assertEqual(row["decision_impact"], "Seat")

    def test_a_request_without_a_trade_off_is_filed_as_unstated(self):
        folder, identity, directory = self.fresh("unstated")
        self.sealed(folder)
        self.ask(folder, identity, "input-v1")
        self.reply(folder, identity, 1)
        evidence = self.w / "evidence.tsv"
        evidence.write_text("a\tb\n1\t2\n")
        answer = consult.operation(self.repo, folder, SimpleNamespace(
            command="more", round=1, why="新的观测", issue=None, evidence=evidence))
        self.assertEqual(answer, "REQUESTED 2")
        row = [r for r in budget.read(directory) if r["round"] == "2"][0]
        self.assertEqual(row["decision_impact"], "UNSTATED")
        self.assertEqual(row["state"], budget.AWAITING_PREVIOUS)

    def test_a_case_without_any_trade_off_cannot_be_continued(self):
        folder, identity, directory = self.fresh("empty")
        self.ask(folder, identity, "input-v1")
        self.reply(folder, identity, 1)
        answer = consult.operation(self.repo, folder, SimpleNamespace(
            command="more", round=1, why="继续", issue="Seat", evidence=None))
        self.assertEqual(answer, "NO_NEW_BASIS")
        self.assertEqual(self.state(directory, 1), budget.NO_NEW_BASIS)

    def side_run(self, name="side"):
        folder, identity, directory = self.fresh(name)
        (folder / "request.md").write_text("比较两个装夹工艺。")
        return folder, identity, directory

    def test_side_status_never_reserves_or_updates_even_at_cap(self):
        folder, identity, directory = self.side_run()
        ticket, new = budget.digest("ask"), budget.digest("next")
        directory.rmdir()

        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.w.rglob("*")}

        def expect(subject, status, number):
            before = snapshot()
            self.assertEqual(consult.side_status(self.repo, folder, subject), (status, number))
            self.assertEqual(before, snapshot())

        with patch.object(consult, "budget", None):
            expect(ticket, "TOOL_UNAVAILABLE", 0)
        expect(ticket, "NEW", 0)
        self.ask(folder, identity, "input-v1")
        expect(ticket, "AWAIT_PREVIOUS", 1)
        self.reply(folder, identity, 1)
        expect(ticket, "NEW", 0)
        consult.reserve_side(self.repo, folder, ticket)
        expect(ticket, "PENDING", 2)
        expect(new, "AWAIT_PREVIOUS", 2)
        note = self.w / "report.md"
        note.write_text("复核")
        consult.record_side(self.repo, folder, ticket, 2, note)
        expect(ticket, "REUSE", 2)
        expect(new, "NEW", 0)
        self.ask(folder, identity, "issue-Seat")
        expect(new, "ROUND_LIMIT", 3)
        expect(ticket, "REUSE", 2)
        report = self.w / "side-side" / ticket / "diagnosis.md"
        report.write_text("changed")
        expect(ticket, "SUMMARY_DRIFT", 2)
        report.unlink()
        expect(ticket, "NO_ORIGINAL", 2)
        (folder/"request.md").write_text("关闭次级模型咨询。")
        expect(ticket, "USER_DISABLED", 0)

    def test_side_diagnosis_shares_real_rounds_and_needs_verified_predecessors(self):
        folder, identity, directory = self.side_run()
        ticket = budget.digest("action A")
        self.ask(folder, identity, "input-v1")
        self.assertEqual(consult.reserve_side(self.repo, folder, ticket), ("AWAIT_PREVIOUS", 1))
        self.reply(folder, identity, 1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            result = list(pool.map(lambda _: consult.reserve_side(self.repo, folder, ticket), range(4)))
        self.assertEqual(result.count(("REQUESTED", 2)), 1)
        self.assertEqual(result.count(("REUSE", 2)), 3)
        self.assertFalse((folder / "question-2.md").exists())
        self.assertEqual(self.ask(folder, identity, "issue-Seat")[0], "AWAIT_PREVIOUS")
        with self.assertRaisesRegex(ValueError, "NOT_ROUND_OWNER"):
            self.reply(folder, identity, 2)
        note = self.w / "response.md"
        note.write_bytes("理由和反例\r\n应先核支承来源。\n".encode())
        self.assertEqual(consult.record_side(self.repo, folder, ticket, 2, note),
                         budget.digest(note.read_bytes()))
        self.assertEqual(consult.read_side(self.repo, folder, ticket, 2), note.read_bytes())
        self.assertEqual(self.ask(folder, identity, "issue-Seat")[0:2], ("REQUESTED", 3))
        self.assertEqual(consult.reserve_side(self.repo, folder, budget.digest("B")), ("ROUND_LIMIT", 3))
        self.assertEqual(consult.reserve_side(self.repo, folder, ticket), ("REUSE", 2))
        self.assertEqual(consult.read_side(self.repo, folder, ticket, 2), note.read_bytes())
        self.assertEqual(budget.limits(self.repo,identity)["rounds_left"],0)

    def test_side_no_first_round_and_cross_folder_duplicate(self):
        folder, identity, directory = self.side_run()
        other = self.w / "peer"
        other.mkdir()
        for p in ("request.md","consult.tsv"):
            (other/p).write_bytes((folder/p).read_bytes())
        ticket = budget.digest("side01")
        new = budget.digest("side02")
        self.assertEqual(consult.reserve_side(self.repo, folder, ticket), ("REQUESTED", 1))
        self.assertEqual(consult.reserve_side(self.repo, other, ticket), ("REUSE", 1))
        self.assertEqual(consult.side_status(self.repo, other, ticket), ("PENDING", 1))
        self.assertEqual(consult.reserve_side(self.repo, folder, new), ("AWAIT_PREVIOUS", 1))
        note = self.w / "note.md"
        note.write_text("新的意见")
        with self.assertRaisesRegex(ValueError, "NOT_ROUND_OWNER"):
            consult.record_side(self.repo, other, ticket, 1, note)
        consult.record_side(self.repo, folder, ticket, 1, note)
        self.assertEqual(consult.read_side(self.repo, other, ticket, 1), note.read_bytes())
        self.assertEqual(consult.side_status(self.repo, other, ticket), ("REUSE", 1))
        self.assertEqual(consult.side_status(self.repo, other, new), ("NOT_ROUND_OWNER", 1))
        self.assertEqual(consult.reserve_side(self.repo, other, new), ("NOT_ROUND_OWNER", 1))
        self.assertEqual(consult.reserve_side(self.repo, folder, new), ("REQUESTED", 2))
        self.assertEqual(self.state(directory, 1), "ANSWERED")
        self.assertEqual(self.state(directory, 2), "AWAITING_PREVIOUS")

    def test_side_drift_and_fake_reply_do_not_unlock_a_round(self):
        folder, identity, directory = self.side_run()
        ticket, new = budget.digest("old"), budget.digest("new")
        self.assertEqual(consult.reserve_side(self.repo,folder,ticket), ("REQUESTED",1))
        note = self.w / "note.md"
        note.write_text("  \n")
        with self.assertRaisesRegex(ValueError, "EMPTY_ADVICE"):
            consult.record_side(self.repo,folder,ticket,1,note)
        note.write_text("建议")
        with self.assertRaisesRegex(ValueError, "NOT_ROUND_OWNER"):
            consult.record_side(self.repo,folder,new,1,note)
        (folder/"opinion-1.md").write_bytes(note.read_bytes())
        (directory/"r1.reply").write_text(budget.digest(note.read_bytes()))
        self.assertEqual(consult.reserve_side(self.repo,folder,new), ("AWAIT_PREVIOUS",1))
        consult.record_side(self.repo,folder,ticket,1,note)
        note.write_text("changed")
        with self.assertRaisesRegex(ValueError, "SIDE_REPORT_CONFLICT"):
            consult.record_side(self.repo,folder,ticket,1,note)
        (self.w/"side-side"/ticket/"diagnosis.md").write_text("damaged")
        with self.assertRaisesRegex(ValueError, "SIDE_REPORT_DRIFT"):
            consult.read_side(self.repo,folder,ticket,1)
        self.assertEqual(consult.reserve_side(self.repo,folder,new), ("AWAIT_PREVIOUS",1))
        self.assertEqual(self.state(directory, 1), "SUMMARY_DRIFT")
        self.assertFalse((directory/"r2.tsv").exists())

    def test_side_user_control_and_no_manufactured_subject(self):
        folder, identity, directory = self.side_run()
        ticket = budget.digest("disabled")
        for text in ("仅用本地资料。","关闭次级模型咨询。","关闭额外咨询。"):
            (folder/"request.md").write_text(text)
            self.assertEqual(consult.reserve_side(self.repo,folder,ticket), ("USER_DISABLED",0))
        (folder/"request.md").write_text("测试")
        cfg=folder/"consult.tsv"
        cfg.write_text(cfg.read_text().replace("auto", "off"))
        self.assertEqual(consult.reserve_side(self.repo,folder,ticket), ("USER_DISABLED",0))
        with self.assertRaisesRegex(ValueError,"SIDE_RESERVATION_ONLY"):
            self.ask(folder,identity,"side-"+ticket)
        with self.assertRaisesRegex(ValueError,"INVALID_SIDE_TICKET"):
            consult.reserve_side(self.repo,folder,"short")
        self.assertFalse(list(directory.iterdir()))

if __name__ == "__main__":
    unittest.main()
