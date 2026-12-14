"""Synthetic counterexamples to single-metric seal selection."""
from dataclasses import replace
from math import inf, nan, pi
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from seal_iteration import Case, load_case


class JointScreen(unittest.TestCase):
    # Dimensionless ratios and millimetres in a synthetic case.
    def setUp(self):
        self.base = Case((9., 11.), (8., 8.5), pi*11**2/4, (.1, .3), .95, .1, (.1, .2))
        self.probe = (-.01, .05)

    def test_neither_single_change_closes_both_questions(self):
        base = self.base
        # Equality at a stop is insufficient. Ring sorting cannot fix a metal gap.
        self.assertEqual(min(base.gaps), 0)
        self.assertEqual(base.propose(self.probe).challenge(self.probe), ["不能排除金属提前接触"])
        changed = base.with_plane(.05)
        self.assertEqual(changed.challenge(self.probe), ["小端压缩不足", "大端填充过高"])
        self.assertEqual(changed.height, (8.05, 8.45))
        self.assertEqual(changed.propose(self.probe).challenge(self.probe), [])
        self.assertEqual(base.height, (8., 8.5))

    def test_inverse_boundaries_and_outside_witnesses(self):
        candidate = self.base.with_plane(.05).propose(self.probe)
        # At the thin end 0.99 c² (1-s_min)² == H_max². At the thick end fill controls.
        lower, upper = candidate.section
        self.assertAlmostEqual(.99 * lower**2 * .9**2, 8.45**2)
        self.assertAlmostEqual(1.05 * upper**2, .95 * 11**2)
        self.assertTrue(candidate.challenge((-.010001, .05)))
        self.assertTrue(candidate.challenge((-.01, .050001)))
        self.assertIsNone(self.base.propose((-.8, 1.)))
        # When the cavity is large, high squeeze rather than fill should bind.
        wide = replace(candidate, section=self.base.section, area_min=1000, squeeze=(.1, .21))
        result = wide.propose(self.probe)
        self.assertEqual(result.challenge(self.probe), [])
        self.assertEqual(result.challenge((-.01, .050001)), ["大端压缩过高"])

    def test_unknown_inputs_and_wrong_evidence_do_not_select_a_default(self):
        for bad in ((-1, .04), (.1, .2), (-.1, -.05), (nan, .1), (0, inf)):
            with self.assertRaises(ValueError):
                self.base.propose(bad)
        with self.assertRaises(ValueError):
            self.base.with_plane(10)  # micrometres supplied as millimetres
        with self.assertRaises(ValueError):
            replace(self.base, before_plane=())
        with self.assertRaisesRegex(ValueError, "PDR1_IDENTITY_MISMATCH"):
            load_case(Path(__file__).resolve())

    def test_micrometre_round_trip_cannot_create_clearance(self):
        # Before the guard, subtracting 1.18 µm from 0.00118 mm gave +2.17e-19.
        case = replace(self.base, plane=1.18/1000, before_plane=(.00118, .00119))
        self.assertEqual(sum(g > 0 for g in case.gaps), 1)
        self.assertEqual(case.propose(self.probe).challenge(self.probe), ["不能排除金属提前接触"])

    def test_dry_point_intersection_is_not_empty_or_a_positive_width(self):
        case = replace(self.base, fill_limit=.867).with_plane(.05).propose((0, 0))
        self.assertEqual(case.volume_interval(), (0, 0))
        self.assertEqual(case.challenge((0, 0)), [])
        self.assertTrue(case.challenge((0, .000001)))
        self.assertIsNone(replace(case, fill_limit=.866).volume_interval())
