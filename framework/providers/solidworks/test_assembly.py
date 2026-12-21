
import hashlib
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from assembly import Instance, initial_action, inspect_cold


class AssemblyTest(unittest.TestCase):
    def test_rebuild_warning_not_cleared_by_a_later_regen(self):
        def action(warning, needs=1):
            return initial_action(error=0, warning=warning, document_needs_rebuild=needs)
        self.assertEqual(action(32), "UPDATE_COPY_THEN_REOPEN")
        self.assertEqual(action(32, 0), "REVIEW")
        for value in [0, 33, 2, None, False]:
            self.assertEqual(action(value), "REVIEW")
        self.assertEqual(action(0, 0), "CHECK_REFERENCES")

    def test_wrong_part_pose_and_multiplicity(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder).absolute() / "example.SLDPRT"
            f.write_bytes(b"test")
            ref = Instance(f.name, hashlib.sha256(f.read_bytes()).hexdigest(),
                           "Example", True, (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1))
            entry = ("Bolt-1", f, f, ref)
            def check(*items, warning=0):
                return inspect_cold(error=0, warning=warning, document_needs_rebuild=0,
                                    expected={"Bolt-1": (f, ref)}, resolved=items,
                                    translation_tol_m=1e-8, matrix_tol=1e-10)
            self.assertEqual(check(entry), ())
            self.assertIn("COLD_OPEN", check(entry, warning=32))
            self.assertIn("Bolt-1:MISSING", check())
            self.assertIn("EXTRA_OR_DUPLICATE", check(entry, entry))
            self.assertIn("Bolt-1:WRONG_LOCATION", check(("Bolt-1", f, f.parent.parent/f.name, ref)))
            self.assertIn("Bolt-1:UNRESOLVED", check(("Bolt-1", f, None, ref)))
            for trans, issue in [(1e-6, "POSE"), (float("nan"), "UNRESOLVED")]:
                m = ref.transform[:9] + (trans, 0, 0, 1)
                self.assertIn("Bolt-1:"+issue, check((*entry[:3], replace(ref, transform=m))))
            f.write_bytes(b"different")
            self.assertIn("Bolt-1:REVISION", check(entry))


class MotionTest(unittest.TestCase):
    def test_distance_alone_does_not_confirm_pose(self):
        from assembly import MotionSample, inspect_axial_cycle
        zero = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1)
        z0 = MotionSample(.042, zero, 0, True)
        up = MotionSample(.052, zero[:11] + (.010, 1), 0, True)

        def check(*rows):
            return inspect_axial_cycle(travel_m=(0, .01, 0), samples=rows,
                                       origin_setting_m=.042, centre_xy_m=(.3, 0),
                                       signed_lead_m=None, observed_lead_m=None,
                                       length_tol_m=1e-8, matrix_tol=1e-8)
        self.assertFalse(check(z0, up, z0))
        other_side = replace(z0, transform=zero[:11] + (-.084, 1))
        self.assertIn("0:POSE", check(other_side, up, z0))
        self.assertIn("INCOMPLETE_CYCLE", check(z0, up))
        self.assertIn("1:UNSOLVED", check(z0, replace(up, needs_rebuild=1), z0))
        self.assertIn("2:UNRESOLVED", check(z0, up, replace(z0, setting_m=float("nan"))))

    def test_screw_lead_and_sense(self):
        from assembly import MotionSample, inspect_axial_cycle
        start = MotionSample(.003, (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1), 0, True)
        quarter = MotionSample(.00375, (0, 1, 0, -1, 0, 0, 0, 0, 1, .3, -.3, .00075, 1), 0, True)

        def check(lead=.003, observed=.003, rise=.00075):
            return inspect_axial_cycle(travel_m=(0, rise, 0), samples=(start, quarter, start),
                                       origin_setting_m=.003, centre_xy_m=(.3, 0),
                                       signed_lead_m=lead, observed_lead_m=observed,
                                       length_tol_m=1e-8, matrix_tol=1e-8)
        self.assertFalse(check())
        self.assertIn("1:POSE", check(lead=-.003))
        self.assertIn("PITCH", check(observed=.001))
        self.assertIn("AMBIGUOUS_DIRECTION", check(rise=.0015))

    def test_correct_pose_with_unresolved_constraint_is_not_a_pass(self):
        from assembly import MotionSample, inspect_axial_cycle
        # The signed matrix matches three quarters of a turn even when the
        # motion solver reports that a degree of freedom is still unresolved.
        start = MotionSample(.003, (1,0,0,0,1,0,0,0,1,0,0,0,1), 0, True)
        pose = MotionSample(.00525, (0,-1,0,1,0,0,0,0,1,.3,.3,.00225,1), 0, True)
        def trial(sample):
            return inspect_axial_cycle(travel_m=(0,.00225,0), samples=(start,sample,start),
                                       origin_setting_m=.003, centre_xy_m=(.3,0),
                                       signed_lead_m=.003, observed_lead_m=.003,
                                       length_tol_m=1.e-8, matrix_tol=1.e-8)
        self.assertEqual(trial(pose), ())
        for value in (False, None, 2, 3):
            self.assertEqual(trial(replace(pose, constrained=value)), ("1:UNSOLVED",))
