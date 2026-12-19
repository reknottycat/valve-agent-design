"""Regression for the missing physical stop control on a propagation path."""
from pathlib import Path
from hashlib import sha256
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from contact_order import HEADER, classify, reviewed


def row(event, role, near, far, frame="guide"):
    return f"A\tr1\ton\tslider\t{frame}\t+x\t{event}\t{role}\t{near}\t{far}\tsource"


class ContactOrder(unittest.TestCase):
    def setUp(self):
        self.chain = [HEADER, row("stroke", "drive", "5", "6"),
                      row("face", "interface", "3", "4")]

    def test_guaranteed_stop_must_precede_first_possible_contact(self):
        self.assertEqual(classify(self.chain)[0][2], "REACHABLE")
        for role, end, expected in (("limit", "2.999", "EXCLUDED"),
                                    ("limit", "3", "UNRESOLVED"),
                                    ("possible_limit", "2.999", "UNRESOLVED"),
                                    ("limit", "?", "UNRESOLVED")):
            with self.subTest(role=role, end=end):
                result = classify(self.chain + [row("stop", role, "2", end)], {("A", "stop")})
                self.assertEqual(result[0][2], expected)

    def test_same_stop_can_allow_one_contact_and_exclude_the_next(self):
        result = classify(self.chain + [row("stop", "limit", "4", "4.1"),
                                        row("next", "interface", "4.2", "?")], {("A", "stop")})
        self.assertEqual([r[2] for r in result], ["REACHABLE", "EXCLUDED"])
        self.assertEqual(result[1][-1], "stop")

    def test_unknown_stroke_and_unknown_obstacle_do_not_prove_a_block(self):
        result = classify([HEADER, row("motion", "drive", "?", "?"),
                           row("clip", "possible_limit", "1", "2"), self.chain[-1]])
        self.assertEqual(result[0][2], "UNRESOLVED")

    def test_unreviewed_limit_cannot_hide_a_reachable_interface(self):
        lines = self.chain + [row("stop", "limit", "2", "2.5")]
        self.assertEqual(classify(lines)[0][2], "UNRESOLVED")
        table = "\n".join(lines).encode()
        basis = b"Synthetic test only. Positive engagement. Required load verified."
        review = ("table_sha256\ttrace\tevent\tbasis_sha256\tengagement\tload_capacity\n"
                  f"{sha256(table).hexdigest()}\tA\tstop\t{sha256(basis).hexdigest()}\t"
                  "Positive engagement\tRequired load verified\n").encode()
        trusted = sha256(review).hexdigest()
        approved = reviewed(table, basis, review, trusted)
        self.assertEqual(classify(lines, approved)[0][2], "EXCLUDED")
        for raw, doc, lock in ((table, basis, "x"), (table, b"Other test", trusted),
                               (table + b" ", basis, trusted)):
            with self.assertRaises(ValueError):
                reviewed(raw, doc, review, lock)

    def test_do_not_merge_frames_or_accept_broken_intervals(self):
        for bad in (row("stop", "limit", "1", "2", "other"),
                    row("other", "drive", "2", "3"),
                    row("limit", "limit", "3", "2"),
                    row("x", "limit", "NaN", "3"),
                    row("x", "limit", "-1", "0")):
            with self.assertRaises(ValueError):
                classify(self.chain + [bad])


if __name__ == "__main__":
    unittest.main()
