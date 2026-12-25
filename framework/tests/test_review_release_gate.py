"""Offline fixtures for the review-to-release readiness gate."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


TOOLS = Path(__file__).resolve().parents[1] / "tools"
FRAMEWORK = TOOLS.parent
TOOL = TOOLS / "review_release_gate.py"
sys.path.insert(0, str(TOOLS))
import review_release_gate as gate


MANIFEST = "a" * 64


def valid_state():
    return {
        "revision": "R-TEST",
        "state": "DRAFT",
        "freeze": {
            "frozen": True,
            "revision": "R-TEST",
            "manifest_sha256": MANIFEST,
        },
        "drawing_author": "author-a",
        "rectifiers": [],
        "rounds": [
            {
                "round": 1,
                "status": "COMPLETE",
                "manifest_sha256": MANIFEST,
                "unresolved": 0,
            },
            {
                "round": 2,
                "status": "COMPLETE",
                "manifest_sha256": MANIFEST,
                "unresolved": 0,
            },
        ],
        "reviewers": {
            "round_1": {"id": "checker-1", "independent": True},
            "round_2": {"id": "independent-2", "independent": True},
        },
        "open_issues": [],
        "hold": [],
        "conflicts": [],
        "unknowns": [],
        "stale": [],
        "old_drawing_references": [],
        "blocked": [],
        "no_transfer": [],
    }


def reason_codes(result):
    return [reason["code"] for reason in result["reasons"]]


class ReviewReleaseGateTests(unittest.TestCase):
    def test_positive_reaches_ready_for_human_signoff_only(self):
        result = gate.evaluate_gate(valid_state())
        self.assertEqual(result["status"], "READY_FOR_HUMAN_SIGNOFF")
        self.assertFalse(result["blocked"])
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["review_state"], "READY_FOR_HUMAN_SIGNOFF")
        self.assertEqual(result["max_automated_state"], "READY_FOR_HUMAN_SIGNOFF")
        self.assertEqual(result["human_signoff"]["state"], "PENDING_EXTERNAL")
        self.assertFalse(result["human_signoff"]["automated"])
        self.assertFalse(result["release_authorized"])
        self.assertEqual(result["transfer"], "NO_TRANSFER")
        self.assertEqual(result["next_action"], "SUBMIT_FOR_EXTERNAL_HUMAN_SIGNOFF")
        self.assertNotIn("RELEASED", gate.AUTO_STATES)
        self.assertNotIn("HUMAN_SIGNOFF", gate.AUTO_STATES)
        transition = gate.request_transition(valid_state(), gate.HIGHEST_AUTO_STATE)
        self.assertEqual(transition["status"], "READY_FOR_HUMAN_SIGNOFF")

    def test_unfrozen_or_revision_mismatch_blocks(self):
        cases = []
        state = valid_state()
        del state["freeze"]
        cases.append(("missing", state, "UNFROZEN"))
        state = valid_state()
        state["freeze"]["frozen"] = False
        cases.append(("false", state, "UNFROZEN"))
        state = valid_state()
        state["freeze"]["manifest_sha256"] = ""
        cases.append(("no manifest", state, "UNFROZEN"))
        state = valid_state()
        state["freeze"]["manifest_sha256"] = "not-a-sha256"
        cases.append(("bad manifest", state, "UNFROZEN"))
        state = valid_state()
        state["freeze"]["revision"] = "R-OTHER"
        cases.append(("revision", state, "REVISION_MISMATCH"))
        for label, state, code in cases:
            with self.subTest(label=label):
                result = gate.evaluate_gate(state)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertIn(code, reason_codes(result))
                self.assertFalse(result["summary"]["freeze_valid"])
                if label != "revision":
                    self.assertEqual(result["review_state"], "DRAFT")

    def test_zero_and_one_of_two_rounds_block(self):
        state = valid_state()
        state["rounds"] = []
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("ROUNDS_INCOMPLETE", reason_codes(result))
        detail = next(r["detail"] for r in result["reasons"] if r["code"] == "ROUNDS_INCOMPLETE")
        self.assertIn("0/2", detail)
        self.assertEqual(result["summary"]["rounds_completed"], 0)
        self.assertEqual(result["summary"]["missing_rounds"], [1, 2])
        self.assertEqual(result["review_state"], "REVIEW_ROUND_1")

        state = valid_state()
        state["rounds"] = state["rounds"][:1]
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("ROUNDS_INCOMPLETE", reason_codes(result))
        detail = next(r["detail"] for r in result["reasons"] if r["code"] == "ROUNDS_INCOMPLETE")
        self.assertIn("1/2", detail)
        self.assertEqual(result["summary"]["rounds_completed"], 1)
        self.assertEqual(result["summary"]["missing_rounds"], [2])
        self.assertEqual(result["review_state"], "REVIEW_ROUND_2")
        self.assertEqual(result["next_action"], "COMPLETE_INDEPENDENT_ROUND_2")

    def test_skipped_round_blocks(self):
        state = valid_state()
        state["rounds"] = [state["rounds"][1]]
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("ROUND_SEQUENCE_INVALID", reason_codes(result))
        self.assertIn("ROUNDS_INCOMPLETE", reason_codes(result))
        detail = next(r["detail"] for r in result["reasons"] if r["code"] == "ROUND_SEQUENCE_INVALID")
        self.assertIn("跳轮", detail)

        state = valid_state()
        state["rounds"][1]["round"] = 3
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("ROUND_SEQUENCE_INVALID", reason_codes(result))

    def test_second_round_must_be_independent(self):
        for label, mutate in (
            ("same author", lambda s: s["reviewers"]["round_2"].update(id="author-a")),
            ("same rectifier", lambda s: (s["rectifiers"].append("author-b"),
                                          s["reviewers"]["round_2"].update(id="author-b"))),
            ("same first reviewer", lambda s: s["reviewers"]["round_2"].update(id="checker-1")),
            ("flag false", lambda s: s["reviewers"]["round_2"].update(independent=False)),
        ):
            with self.subTest(label=label):
                state = valid_state()
                mutate(state)
                result = gate.evaluate_gate(state)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertIn("SECOND_ROUND_NOT_INDEPENDENT", reason_codes(result))
                self.assertNotEqual(result["review_state"], "READY_FOR_HUMAN_SIGNOFF")

        state = valid_state()
        del state["reviewers"]["round_2"]["independent"]
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("SECOND_ROUND_INDEPENDENCE_UNVERIFIED", reason_codes(result))

        state = valid_state()
        state["people"] = {
            "p-author": {"name": "Zhang San"},
            "p-checker": {"name": "zhang san"},
        }
        state["drawing_author"] = "p-author"
        state["reviewers"]["round_2"]["id"] = "p-checker"
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("SECOND_ROUND_NOT_INDEPENDENT", reason_codes(result))

        state = valid_state()
        state["people"] = {"p-author": {"name": "Alice"}, "p-peer": {"name": "Bob"}}
        state["drawing_author"] = "p-author"
        state["rectifiers"] = ["p-rectifier"]
        state["people"]["p-rectifier"] = {"name": "Carol"}
        state["reviewers"]["round_2"]["id"] = "p-peer"
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "READY_FOR_HUMAN_SIGNOFF")

    def test_round_evidence_must_bind_to_frozen_manifest(self):
        cases = []
        state = valid_state()
        state["rounds"][1]["unresolved"] = 1
        cases.append(("unresolved", state, "ROUND_2_UNRESOLVED"))
        state = valid_state()
        state["rounds"][1]["manifest_sha256"] = "b" * 64
        cases.append(("manifest mismatch", state, "ROUND_2_MANIFEST_MISMATCH"))
        state = valid_state()
        state["rounds"][0]["manifest_sha256"] = ""
        cases.append(("manifest missing", state, "ROUND_1_MANIFEST_MISSING"))
        state = valid_state()
        state["reviewers"]["round_2"]["id"] = ""
        cases.append(("reviewer missing", state, "ROUND_2_REVIEWER_MISSING"))
        for label, state, code in cases:
            with self.subTest(label=label):
                result = gate.evaluate_gate(state)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertIn(code, reason_codes(result))

    def test_unresolved_collections_block(self):
        cases = (
            ("open_issues", [{"id": "I-1"}], "OPEN_ISSUES"),
            ("hold", ["Q01"], "UNRESOLVED_HOLD"),
            ("conflicts", [{"id": "view:X:1", "code": "PLAN_DRIFT"}], "UNRESOLVED_CONFLICT"),
            ("unknowns", [{"id": "B01", "code": "MASS_UNKNOWN"}], "UNRESOLVED_UNKNOWN"),
            ("stale", ["view:B01_Z_N02:1"], "UNRESOLVED_STALE"),
            ("old_drawing_references",
             [{"object": "view:B01_Z_N02:1", "reference": "B01_N01", "expected": "B01_N02"}],
             "OLD_DRAWING_REFERENCE"),
            ("blocked", ["B01"], "OBJECTS_BLOCKED"),
            ("no_transfer", ["B01"], "NO_TRANSFER"),
        )
        for field, value, code in cases:
            with self.subTest(field=field):
                state = valid_state()
                state[field] = copy.deepcopy(value)
                result = gate.evaluate_gate(state)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertIn(code, reason_codes(result))
                self.assertEqual(result["review_state"], "REVIEW_ROUND_2")
                self.assertFalse(result["release_authorized"])

    def test_automatic_signoff_and_release_are_rejected(self):
        for target in ("HUMAN_SIGNOFF", "APPROVED", "RELEASED", "released", "Approved"):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ValueError, "EXTERNAL_HUMAN_ACTION_REQUIRED"):
                    gate.request_transition(valid_state(), target)

        claims = (
            ("state", "APPROVED"),
            ("status", "RELEASED"),
            ("requested_state", "APPROVED"),
            ("target_state", "RELEASED"),
            ("request", {"state": "RELEASED"}),
            ("human_signoff", {"signed": True}),
        )
        for key, value in claims:
            with self.subTest(key=key):
                state = valid_state()
                state[key] = value
                with self.assertRaises(ValueError):
                    gate.evaluate_gate(state)

        blocked_state = valid_state()
        blocked_state["hold"] = ["Q01"]
        with self.assertRaisesRegex(ValueError, "REVIEW_GATE_BLOCKED"):
            gate.request_transition(blocked_state, "READY_FOR_HUMAN_SIGNOFF")

    @unittest.skipUnless(gate.find_project_root() is not None, "private R05Q project snapshot is not distributed in the public repository")
    def test_real_r05q_export_blocks_with_current_snapshot(self):
        root = gate.find_project_root()
        self.assertIsNotNone(root)
        paths = gate.default_r05q_paths(root)
        state = gate.state_from_r05q(
            paths["graph"],
            paths["status"],
            paths["issues"],
            paths["blocked"],
            hold_ledger_path=paths["hold_ledger"],
            project_root=root,
        )
        result = gate.evaluate_gate(state)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(result["blocked"])
        self.assertEqual(result["review_state"], "DRAFT")
        codes = set(reason_codes(result))
        self.assertTrue({
            "UNFROZEN",
            "ROUNDS_INCOMPLETE",
            "UNRESOLVED_HOLD",
            "UNRESOLVED_CONFLICT",
            "UNRESOLVED_UNKNOWN",
            "UNRESOLVED_STALE",
            "OLD_DRAWING_REFERENCE",
            "OBJECTS_BLOCKED",
            "NO_TRANSFER",
        } <= codes)
        summary = result["summary"]
        self.assertEqual(summary["rounds_completed"], 0)
        self.assertEqual(summary["rounds_required"], 2)
        self.assertEqual(summary["parent_hold_count"], 27)
        self.assertEqual(summary["configuration_hold_count"], 11)
        self.assertEqual(summary["hold_count"], 38)
        self.assertEqual(summary["conflict_count"], 2)
        self.assertEqual(summary["unknown_count"], 44)
        self.assertEqual(summary["stale_count"], 9)
        self.assertEqual(summary["old_drawing_reference_count"], 2)
        self.assertEqual(summary["blocked_object_count"], 72)
        self.assertEqual(summary["no_transfer_count"], 140)

        parent_ids = {f"Q{number:02d}" for number in range(1, 28)}
        parent_holds = {
            item["id"] for item in state["hold"]
            if item.get("scope") == "legacy_release_parent"
        }
        self.assertEqual(parent_holds, parent_ids)
        config_holds = {
            item["id"] for item in state["hold"]
            if item.get("scope") == "configuration_node"
        }
        self.assertEqual(len(config_holds), 11)
        old_refs = {
            item["object"]: (item["reference"], item["expected"])
            for item in state["old_drawing_references"]
        }
        self.assertEqual(old_refs, {
            "view:B01_Z_N02:1": ("B01_N01", "B01_N02"),
            "view:S03-U_N01:1": ("B01_N01", "B01_N02"),
        })
        provenance = result["provenance"]
        self.assertEqual(provenance["configuration_graph"]["node_count"], 140)
        self.assertEqual(provenance["same_version_check"]["status_rows"], 140)
        self.assertEqual(provenance["same_version_check"]["issue_rows"], 59)
        self.assertEqual(provenance["same_version_check"]["blocked_rows"], 81)
        self.assertTrue(
            provenance["same_version_check"]["blocked_rows_match_effective_blocked_plus_stale"]
        )
        self.assertEqual(provenance["parent_hold_ledger"]["row_count"], 27)
        self.assertTrue(provenance["parent_hold_ledger"]["all_hold_no_transfer"])
        self.assertFalse(result["release_authorized"])

        without_parent_ledger = gate.state_from_r05q(
            paths["graph"], paths["status"], paths["issues"], paths["blocked"],
            project_root=root,
        )
        without_parent_result = gate.evaluate_gate(without_parent_ledger)
        self.assertEqual(without_parent_result["summary"]["configuration_hold_count"], 11)
        self.assertEqual(without_parent_result["summary"]["parent_hold_count"], 0)
        self.assertEqual(without_parent_result["summary"]["hold_count"], 11)

    @unittest.skipUnless(gate.find_project_root() is not None, "private R05Q project snapshot is not distributed in the public repository")
    def test_cli_default_reports_blocked_and_reasons(self):
        process = subprocess.run(
            [sys.executable, "-B", str(TOOL)],
            cwd=FRAMEWORK,
            capture_output=True,
            text=True,
        )
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertIn("REVIEW_RELEASE_GATE\tR05Q-FIT23-DRAW\tBLOCKED", process.stdout)
        self.assertIn("rounds=0/2", process.stdout)
        self.assertIn("parent=27", process.stdout)
        self.assertIn("config=11", process.stdout)
        self.assertIn("view:B01_Z_N02:1", process.stdout)
        self.assertIn("view:S03-U_N01:1", process.stdout)
        self.assertIn("release_authorized=false", process.stdout)

        process_json = subprocess.run(
            [sys.executable, "-B", str(TOOL), "--json"],
            cwd=FRAMEWORK,
            capture_output=True,
            text=True,
        )
        self.assertEqual(process_json.returncode, 2, process_json.stderr)
        result = json.loads(process_json.stdout)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["summary"]["parent_hold_count"], 27)
        self.assertFalse(result["release_authorized"])

    def test_cli_custom_state_and_new_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            state_path = tmp / "state.json"
            state_path.write_text(json.dumps(valid_state(), ensure_ascii=False), encoding="utf-8")
            out = tmp / "out"
            process = subprocess.run(
                [sys.executable, "-B", str(TOOL), "--state", str(state_path),
                 "--json", "--out-dir", str(out)],
                cwd=FRAMEWORK,
                capture_output=True,
                text=True,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            result = json.loads(process.stdout)
            self.assertEqual(result["status"], "READY_FOR_HUMAN_SIGNOFF")
            self.assertFalse(result["blocked"])
            self.assertEqual(result["human_signoff"]["state"], "PENDING_EXTERNAL")
            self.assertFalse(result["release_authorized"])
            for name in ("state.json", "evaluation.json", "reasons.tsv", "README.md"):
                self.assertTrue((out / name).is_file(), name)
            readme = (out / "README.md").read_text(encoding="utf-8")
            self.assertIn("READY_FOR_HUMAN_SIGNOFF", readme)
            self.assertIn("PENDING_EXTERNAL", readme)
            self.assertIn("不代签", readme)

            repeated = subprocess.run(
                [sys.executable, "-B", str(TOOL), "--state", str(state_path),
                 "--out-dir", str(out)],
                cwd=FRAMEWORK,
                capture_output=True,
                text=True,
            )
            self.assertEqual(repeated.returncode, 2)
            self.assertIn("ERROR", repeated.stderr)

    def test_cli_rejects_state_claiming_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "released.json"
            state = valid_state()
            state["requested_state"] = "RELEASED"
            state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            process = subprocess.run(
                [sys.executable, "-B", str(TOOL), "--state", str(state_path), "--json"],
                cwd=FRAMEWORK,
                capture_output=True,
                text=True,
            )
            self.assertEqual(process.returncode, 2)
            self.assertEqual(process.stdout, "")
            self.assertIn("EXTERNAL_HUMAN_ACTION_REQUIRED", process.stderr)


if __name__ == "__main__":
    unittest.main()
