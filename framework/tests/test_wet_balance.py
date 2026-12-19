"""Public regressions for a missed closed piece and a pressure reference on a truncated surface."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from wet_balance import Surface, audit


def immersed(name, side):
    v = side ** 3
    return Surface(name, 6 * side ** 2, (0, 0, 0), (-v, 0, 0, 0, -v, 0, 0, 0, -v))


class WetBalance(unittest.TestCase):
    def test_loss_of_closed_piece_is_invisible_to_constant_pressure(self):
        big = immersed("body", 2)
        small = immersed("clip", 1)
        spec = dict(expected_m2={"body": 24, "clip": 6}, caps=[], volume_m3=9)
        result = audit(**spec, wet=[big, small])
        self.assertEqual(result.closure_m2, (0, 0, 0))
        self.assertEqual(result.linear_error_m3, (0,) * 9)
        with self.assertRaisesRegex(ValueError, "inventory"):
            audit(**spec, wet=[big])
        # Even if the inventory made the same mistake, an independent volume exposes it.
        wrong = audit(expected_m2={"body": 24}, wet=[big], caps=[], volume_m3=9)
        self.assertEqual(wrong.dforce_dpressure_m2, result.dforce_dpressure_m2)
        self.assertEqual(wrong.linear_error_m3[::4], (1, 1, 1))

    def test_cap_does_not_cancel_wet_load(self):
        # Unit cube centred at (2,3,0). Its top face is dry.
        top = Surface("cap", 1, (0, 0, -1), (0, 0, -2, 0, 0, -3, 0, 0, -.5))
        wet = Surface("shell", 5, (0, 0, 1), (-1, 0, 2, 0, -1, 3, 0, 0, -.5))
        result = audit(expected_m2={"shell": 5}, wet=[wet], caps=[top], volume_m3=1)
        self.assertEqual(result.dforce_dpressure_m2, (0, 0, 1))
        self.assertEqual(result.dmoment_dpressure_m3, (3, -2, 0))
        self.assertEqual(result.closure_m2, (0, 0, 0))
        self.assertEqual(result.linear_error_m3, (0,) * 9)

    def test_finite_numeric_subtype_in_measured_area(self):
        class Measured(float):
            pass

        item = immersed("body", 1)._replace(area_m2=Measured(6))
        result = audit(expected_m2={"body": 6}, wet=[item], caps=[], volume_m3=1)
        self.assertEqual(result.area_errors, {"body": 0.0})

    def test_reject_ambiguous_or_impossible_groups(self):
        cube = immersed("body", 1)
        for wet, caps in [([cube, cube], []), ([cube], [cube]),
                          ([cube._replace(area_m2=True)], []), ([cube._replace(area_m2=float("nan"))], []),
                          ([cube._replace(vector_m2=(0, 0, 7))], []),
                          ([cube._replace(first_m3=(0,)*8)], [])]:
            with self.subTest(wet=wet, caps=caps), self.assertRaises(ValueError):
                audit(expected_m2={"body": 6}, wet=wet, caps=caps, volume_m3=1)
