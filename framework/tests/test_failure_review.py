"""Read-only failure counts. Public regressions only, no real dispatch or release."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import failure_review as fr
import next_action as na


def stamp(second):
    return f"2026-01-01T00:00:{second:02}+00:00"


def events(code, actions, start=0):
    rows = []
    revision = 1
    for tick, action in enumerate(actions.split(), start):
        revision += int(action == "CHANGE")
        actor = {"CHANGE": "eng", "SUBMIT": "eng", "ACCEPT": "rev",
                 "REJECT": "rev", "CLOSE": "app"}.get(action, "lead")
        rows.append(dict(id=f"E{tick}", issue=code, when=stamp(tick), action=action,
                         actor=actor, revision=f"r{revision}", impact="setup",
                         evidence=f"s{tick}", summary=f"record {tick}"))
    return rows


def attempt(code, states, number=1, start=0):
    """Snapshots of one action attempt, already in RECEIPTS column shape."""
    sha = na.digest("input")
    key = na.action_key(code, "E1", "d", "setup", sha, "c", "verify")
    row = dict.fromkeys(na.RECEIPTS, "-")
    row.update(key=key, attempt=str(number), owner="eng", input_sha=sha)
    rows = []
    for tick, state in enumerate(states.split(), start):
        if state == "DISPATCHED":
            row.update(dispatch="out#" + na.digest("out"), receipt="in#" + na.digest("in"))
        if state == "RETURNED":
            row.update(artifact="part", artifact_sha=na.digest("part"), measure="1", exit_code="0")
        if state in ("FAILED", "REVISION_REQUIRED"):
            row["reason"] = "review again"
        rows.append(dict(row, state=state, when=stamp(tick)))
    return rows


class FailureReviewTests(unittest.TestCase):
    def count(self, expected, history=(), formal=(), code="I"):
        markers = fr.streak(code, list(history), list(formal))
        self.assertIsInstance(markers, list)
        self.assertTrue(all(isinstance(x, str) and x.strip() for x in markers))
        self.assertEqual(len(markers), expected, markers)

    def test_existing_record_patterns_without_private_files(self):
        # Anonymous D03 histories: submitted, returned after submission,
        # and revision still awaiting review after one earlier return.
        submitted = "FOUND RETURN CHANGE SUBMIT"
        log = (events("I", submitted) + events("I-B", submitted + " RETURN", 4)
               + events("I-C", submitted + " RETURN CHANGE SUBMIT", 9))
        self.count(0, formal=log)
        self.count(1, formal=log, code="I-B")
        self.count(1, formal=log, code="I-C")

    def test_only_submitted_work_can_be_rejected(self):
        log = events("I", "FOUND RETURN CHANGE SUBMIT REJECT CHANGE SUBMIT RETURN")
        self.count(0, formal=log[:2])
        self.count(1, formal=log[:5])
        self.count(2, formal=log)
        self.count(0, formal=events("I", "FOUND RETURN CHANGE SUBMIT ACCEPT RETURN"))

    def test_not_sent_or_awaiting_disposition_is_not_a_failure(self):
        for states in ("CLAIMED FAILED", "CLAIMED DISPATCHED", "CLAIMED DISPATCHED RETURNED"):
            with self.subTest(states=states):
                self.count(0, attempt("I", states))

    def test_dispatch_and_return_must_belong_to_the_same_attempt_and_issue(self):
        sent = attempt("I", "CLAIMED DISPATCHED FAILED")
        self.count(1, sent + attempt("I", "CLAIMED FAILED", 2, 3))
        self.count(0, attempt("I-B", "CLAIMED DISPATCHED FAILED") +
                   attempt("I", "CLAIMED FAILED", start=3))
        returned = attempt("I", "CLAIMED DISPATCHED RETURNED REVISION_REQUIRED", 2, 4)
        self.count(2, sent + returned)
        self.count(0, sent[:2] + returned[-1:])
        self.count(0, returned[:2] + returned[-1:])

    def test_local_and_formal_rejections_are_not_added_together(self):
        local = attempt("I", "CLAIMED DISPATCHED RETURNED REVISION_REQUIRED")
        formal = events("I", "FOUND RETURN CHANGE SUBMIT REJECT CHANGE SUBMIT RETURN", 4)
        self.count(1, local, formal[:5])
        self.count(2, local, formal)
        self.count(2, local + attempt("I", "CLAIMED DISPATCHED FAILED", 2, 13), formal[:5])

    def test_acceptance_and_closure_reset_only_the_matching_issue(self):
        log = events("I", "FOUND RETURN CHANGE SUBMIT REJECT CHANGE SUBMIT ACCEPT CLOSE "
                     "REOPEN CHANGE SUBMIT RETURN", 10)
        local = attempt("I", "CLAIMED DISPATCHED FAILED")
        self.count(0, local, log[:8])
        self.count(0, local, log[:9])
        self.count(1, local, log)
        self.count(1, attempt("I-B", "CLAIMED DISPATCHED FAILED"), log, code="I-B")
        self.count(1, local + attempt("I", "CLAIMED DISPATCHED FAILED", 2, 25), log[:10])
