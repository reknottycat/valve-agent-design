"""Post-trial controls. Fictional data only, no credit as independent discovery."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import transition_review as review
import study_gate as gate
import path_questions as paths

RECORDS = {
    "E01": "E01 common frame mm. z -9 -6 -5 -4 -3 -2 0 2 3 4 5 6 9. sizes 6 7 8 9 10 11 12.",
    "E02": "E02 observations. chord 1 4. inner 7. boundary −1. lengths 10.1 11.1 12.1.",
}


def entry(owner, feature, kind, low, high, inner, outer="-", gap="-", refs="E01"):
    row = ["rev", "pose", "axis", owner, feature, kind, low, high, inner, outer, gap, refs]
    return "\t".join(map(str, row))


def fixture(opening=10, gap=1, side=1, seat=12, kind="insert"):
    def span(a, b):
        return sorted([side * a, side * b])
    return "\n".join([review.HEADER,
                      entry("wall", "exit", "passage", *span(6, 9), opening),
                      entry("wall", "seat", "passage", *span(0, 6), seat),
                      entry(kind, "flank", "member", *span(2, 4), 7, 11, gap, "E01,E02")])


def access(text):
    profile, parts = review.parse(text, RECORDS)
    return list(review.access(profile, parts[0]))


class TestTransitions(unittest.TestCase):
    def test_changes_with_geometry_not_component_name_or_sign(self):
        for owner in ("insert", "pin", "fixture", "abstract"):
            for side, expected in [(1, "+z"), (-1, "-z")]:
                with self.subTest(owner=owner, side=side):
                    finding, = access(fixture(kind=owner, side=side))
                    self.assertEqual(finding[0], "CHECK_ENDS_BEFORE_PASSAGE")
                    self.assertIn(f"from {expected}", finding[1])
                    self.assertIn(owner, finding[1])
                    self.assertEqual(finding[2], "[E01] [E02]")

    def test_arc_budget_is_not_equivalent_to_diameter_change(self):
        # The mean arc released by a small chord can be larger than the
        # diameter difference and still smaller than the circumference change.
        self.assertEqual(access(fixture(opening=10.1).replace("10.1\t-\t-\tE01",
                                                               "10.1\t-\t-\tE02,E01"))[0][0],
                         "CHECK_ENDS_BEFORE_PASSAGE")
        self.assertEqual(access(fixture(gap=4))[0][0], "CHECK_RECOVERY_AND_CLEARANCE")
        self.assertEqual(access(fixture(gap="-"))[0][0], "CHECK_CHANGE_OF_SECTION")

    def test_no_constriction_at_either_end_and_exact_boundaries(self):
        self.assertEqual(access(fixture(opening=12)), [])
        self.assertEqual(access(fixture(opening=11))[0][0], "PASSAGE_BOUNDARY")
        self.assertEqual(access(fixture(seat=11))[0][0], "NOMINAL_BOUNDARY")
        self.assertEqual(access(fixture(seat=10))[0][0], "SEATED_ENVELOPE_CONFLICT")

    def test_profile_order_two_possible_ends_and_missing_geometry(self):
        both = fixture() + "\n" + entry("wall", "other", "passage", -3, 0, 8)
        rows = access(both)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r[1].split()[2] for r in rows}, {"+z", "-z"})
        self.assertEqual(access(fixture().replace("member\t2\t4", "member\t-2\t4"))[0][0],
                         "OUTSIDE_RECORDED_SPAN")
        for low in (5, 9):
            with self.assertRaises(ValueError):
                access(fixture().replace("passage\t6\t9", f"passage\t{low}\t12"))

    def test_contact_sign_projections_and_other_owner(self):
        def contact(name="p", inner=0, low=0):
            text = "\n".join([review.HEADER, entry("table", "end", "member", -2, 0, 0, 6),
                              entry(name, "side", "member", low, 2, inner, 9)])
            return list(review.contacts(review.parse(text, RECORDS)[1]))
        self.assertEqual(contact()[0][:2], ("NORMAL_ONLY", "p/side>table/end -z | table/end>p/side +z"))
        self.assertEqual(contact(inner=7), [])
        self.assertEqual(contact(inner=6), [])
        self.assertEqual(contact(name="table"), [])
        self.assertEqual(contact(low=-2)[0][0], "OVERLAPPING_ENVELOPES")

    def test_reject_invalid_width_duplicate_and_mixed_scope(self):
        for bad in (fixture(gap=0), fixture(gap=9), fixture(gap=10), fixture(gap="NaN"),
                    fixture().replace("insert", "wall"), fixture().replace("\nrev", "\nother", 1),
                    fixture().replace("E01,E02", "L01"),
                    fixture() + "\n" + fixture().splitlines()[-1],
                    fixture().replace("member\t2\t4\t7", "member\t2\t4\t-")):
            with self.assertRaises(ValueError):
                review.parse(bad, RECORDS)

    def test_mean_chord_and_part_ownership_are_not_inner_bore_or_implicit_graph_links(self):
        for width in (7, 8):
            profile, members = review.parse(fixture(gap=width), RECORDS)
            questions = review.questions(profile, members, ("alien",))
            self.assertTrue(any("CHECK_CUT_GEOMETRY" in v for v in questions))
            self.assertTrue(any("UNBOUND_SECTION_OWNER" in v for v in questions))
            bound = review.questions(profile, members, ("insert", "wall"))
            self.assertFalse(any("UNBOUND_SECTION_OWNER" in v for v in bound))

    def test_missing_passage_cannot_silently_count_as_coverage(self):
        text = "\n".join([review.HEADER, entry("a", "base", "member", 0, 2, 0, 4),
                          entry("b", "top", "member", 4, 5, 0, 6)])
        self.assertTrue(any("MISSING_PASSAGE_PROFILE" in r for r in review.screen(text, RECORDS)))

    def test_unknown_bore_does_not_create_solid_material(self):
        for z, kind in [(2, "CHECK_FACE_FOOTPRINT"), (0, "CHECK_VOLUME_FOOTPRINT")]:
            text = "\n".join([review.HEADER, entry("a", "base", "member", 0, 2, "-", 6),
                              entry("b", "top", "member", z, 5, 0, 6)])
            _, members = review.parse(text, RECORDS)
            self.assertIsNone(members[0].inner)
            row, = review.contacts(members)
            self.assertEqual(row[0], kind)
        with self.assertRaisesRegex(ValueError, "BAD_MEMBER"):
            review.parse(text.replace("\t-\t6", "\t-\t0"), RECORDS)

    def test_radial_boundary_is_not_claimed_as_a_face_or_lost(self):
        text = "\n".join([review.HEADER, entry("a", "base", "member", 0, 2, 0, 6),
                          entry("b", "rim", "member", 2, 4, 6, 9)])
        findings = review.screen(text, RECORDS)
        self.assertTrue(any("REVIEW_RADIAL_BOUNDARY" in r for r in findings))
        self.assertFalse(any("NORMAL_ONLY" in r for r in findings))
        self.assertTrue(any("PROVENANCE_UNVERIFIED" in r for r in findings))

    def test_scope_and_source_binding_no_uncited_or_sign_flipped_values(self):
        for bad in (fixture(gap=1).replace("E01,E02", "E01"),
                    fixture().replace("member\t2", "member\t1.1"),
                    fixture().replace("passage\t6", "passage\t-8")):
            with self.assertRaisesRegex(ValueError, "NOT_IN_CITED"):
                review.parse(bad, RECORDS)

    def test_unbound_label_not_reported_as_physical_discontinuity(self):
        focus = paths.FOCUS + "\nmap\tstart\toneAndTwo\tout\t-\tE01\tidentify source"
        links = (paths.LINKS + "\nidle\tstart\tone\tseen\tE01\tnominal"
                 "\nidle\tone\ttwo\tif\tE02\tunknown\nidle\ttwo\tout\tif\tE01\tconditional")
        results = paths.screen(focus, links, RECORDS)
        self.assertTrue(any("UNBOUND_ROLE" in s for s in results))
        self.assertFalse(any("后续未追到" in s for s in results))

    def test_gate_requires_independent_binding_and_keeps_screen_out_of_selfcheck(self):
        data = {"main.md": "\n".join(RECORDS.values()), "study.md": "look at the record [E01]",
                "focus.tsv": paths.FOCUS + "\nmap\ta\tb\tc\t-\tE01\tcheck continuity",
                "links.tsv": paths.LINKS + "\nstate\ta\tb\tseen\tE01\tknown",
                "sections.tsv": fixture()}
        with tempfile.TemporaryDirectory() as name:
            folder, receipt = Path(name), Path(name) / "manifest"
            digests = []
            for key, raw in data.items():
                (folder / key).write_text(raw)
                digests.append(sha256(raw.encode()).hexdigest() + "  " + key)
            def load(items):
                receipt.write_text("\n".join(items))
                return gate.package(folder, "B", receipt, sha256(receipt.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "UNLOCKED_GEOMETRY"):
                load(digests[:-1])
            files = load(digests)
            self.assertEqual(gate.evaluate("B", files), [])
            output = gate.evaluate("B", files, screen=True)
            self.assertTrue(any("CHECK_ENDS_BEFORE_PASSAGE" in r for r in output))
            (folder / "sections.tsv").write_text(fixture(gap=4))
            with self.assertRaisesRegex(ValueError, "CHANGED_"):
                load(digests)


if __name__ == "__main__":
    unittest.main()
