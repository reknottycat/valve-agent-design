"""Screen possible alternate paths without a pre-filled component chain."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from alternate_support import HEADER, screen


def patch(member, name, sign, z, x=0, y=0):
    return "\t".join(["r", "start", "fixture", member, name, sign+"z",
                      str(x), str(x+1), str(y), str(y+1), str(z), "F."+name])


class AlternateSupport(unittest.TestCase):
    def setUp(self):
        # A fixture pressing an elastic pad, with a guide and a spacer beside it.
        self.parts = [HEADER, patch("press", "tip", "-", 5), patch("pad", "top", "+", 5),
                      patch("pad", "base", "-", 0), patch("table", "seat", "+", 0),
                      patch("press", "ear", "-", 8, 2), patch("guide", "upper", "+", 7, 2),
                      patch("guide", "lower", "-", 3, 2), patch("shim", "a", "+", 3, 2),
                      patch("shim", "b", "-", 0, 2), patch("table", "back", "+", 0, 2)]

    def run_case(self, parts, stroke="?"):
        return screen(parts, driver="press", working="pad", support="table", stroke=stroke)

    def test_finds_parallel_reaction_path_from_surfaces(self):
        base, alt = self.run_case(self.parts)
        self.assertEqual(base[1], "press>pad>table")
        self.assertEqual(alt[:3], ("CHECK_AVAILABLE_TRAVEL", "press>guide>shim>table",
                                   "ear>upper|lower>a|b>back"))
        for movement, label in (("0.999", "BEYOND_ASSUMED_TRAVEL"), ("1", "CHECK_LOAD_SHARING"),
                                ("1.001", "CHECK_LOAD_SHARING")):
            self.assertEqual(self.run_case(self.parts, movement)[1][0], label)

    def test_no_return_support_no_branch(self):
        self.assertEqual(len(self.run_case(self.parts[:-1])), 1)
        parts = self.parts.copy()
        parts[8] = patch("shim", "a", "+", 2, 2)
        self.assertEqual(len(self.run_case(parts)), 1)

    def test_no_shared_projection_and_edge_touch_do_not_create_area(self):
        for x, y in ((0, 0), (1, 0), (2, 1), (2, 2)):
            parts = self.parts.copy()
            parts[5] = patch("press", "ear", "-", 8, x, y)
            self.assertNotIn("press>guide>shim>table", [r[1] for r in self.run_case(parts)])

    def test_edge_only_is_reported_for_review_without_claiming_area(self):
        parts = self.parts.copy()
        parts[5] = patch("press", "ear", "-", 8, 1)
        flags = []
        screen(parts, driver="press", working="pad", support="table", alerts=flags)
        self.assertIn(("REVIEW_EDGE_OR_CORNER", "ear", "upper", "-"), flags)
        self.assertIn(("REVIEW_OCCLUSION", "tip", "seat", "top"), flags)
        self.assertIn(("NO_VISIBLE_BRANCH_IS_NOT_CLEARANCE", "press", "table", "-"), flags)

    def test_cannot_reenter_working_member_and_claim_bypass(self):
        parts = self.parts[:8] + [patch("pad", "pad_side", "+", 3, 2)]
        self.assertEqual(len(self.run_case(parts)), 1)

    def test_partly_exposed_surface_is_not_hidden_by_the_first_obstacle(self):
        parts = self.parts[:5] + [patch("press", "edge", "-", 7, 4),
                                 patch("block", "shield", "+", 6, 4.5),
                                 patch("table", "anvil", "+", 4, 4)]
        self.assertEqual(self.run_case(parts)[1][1], "press>table")

    def test_multiple_independent_paths_and_unknown_contact(self):
        parts = self.parts + [patch("press", "leg", "-", 2, 4), patch("table", "stop", "+", 2, 4)]
        self.assertEqual(self.run_case(parts)[-1][:2], ("CHECK_LOAD_SHARING", "press>table"))

    def test_conflicting_frame_missing_existing_path_and_invalid_inputs(self):
        for parts in ([HEADER, *self.parts[2:]], self.parts + [self.parts[1]],
                      self.parts[:-1] + [self.parts[-1].replace("start", "other")]):
            with self.assertRaises(ValueError):
                self.run_case(parts)
        for value in ("-1", "NaN", "1in", "inf"):
            with self.assertRaises(ValueError):
                self.run_case(self.parts, value)


if __name__ == "__main__":
    unittest.main()
