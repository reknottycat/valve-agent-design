import unittest

from drawing import Witness, inspect_lengths


class DrawingTest(unittest.TestCase):
    def test_view_geometry_instead_of_annotation_text(self):
        base, end = ("section", "length"), ("end", "hole")
        expected = {base: Witness(120, 1, .001), end: Witness(8, 1, .001)}
        def check(*values, unit="mm"):
            return inspect_lengths(expected=expected, observations=values, unit=unit)

        self.assertEqual(check((base, 120), (end, 8)), ())
        self.assertEqual(check((base, 300), (end, 20)),
                         ("section/length:GEOMETRY", "end/hole:GEOMETRY"))
        self.assertIn("end/hole:MISSING", check((base, 120)))
        self.assertIn("UNIT", check((base, 120), (end, 8), unit=None))
        self.assertIn("EXTRA_OR_DUPLICATE", check((base, 120), (base, 120)))
        for bad in [None, True, float("nan"), -8, "8"]:
            self.assertIn("end/hole:NO_MEASUREMENT", check((base, 120), (end, bad)))

    def test_detail_requires_declared_magnification(self):
        key = ("detail", "depth")
        def check(value, multiplier):
            return inspect_lengths(expected={key: Witness(2.5, multiplier, .0001)},
                                   observations=[(key, value)], unit="mm")
        self.assertEqual(check(25, 10), ())
        self.assertIn("detail/depth:GEOMETRY", check(25, 1))
        with self.assertRaises(ValueError):
            check(25, float("nan"))
