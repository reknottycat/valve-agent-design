import unittest
from dataclasses import replace
from exchange import Snapshot, screen


class ExchangeTests(unittest.TestCase):
    def test_adversarial_readback(self):
        a = Snapshot(1, 15, 100., (0, 1, 2, 3, 4, 5), True)
        def diff(b, **extra):
            return screen(a, b, max_relative_volume=.0001, max_coordinate_delta=.01,
                          required=("identity", "local", "detached"),
                          observations=dict(identity=True, local=True, detached=True) | extra)
        self.assertEqual(diff(a), ())
        for key, value, why in [
            ("solids", 2, "readback.solids"), ("solids", True, "readback.solids"),
            ("bounds", (1, 1, 2, 4, 4, 5), "bounds"), ("faces", 16, "review_topology"),
            ("volume", float("nan"), "readback.volume"), ("volume", 100.02, "volume"),
            ("valid", False, "readback.geometry")]:
            with self.subTest(reason=why):
                self.assertIn(why, diff(replace(a, **{key: value})))
        self.assertIn("observation.local", diff(a, local=False))
        self.assertIn("observation.detached", diff(a, detached=None))
        self.assertIn("observation.identity", diff(a, identity="ok"))
        self.assertEqual(screen(a, a, max_relative_volume=0, max_coordinate_delta=0,
                                required=("new_probe",), observations={}),
                         ("observation.new_probe",))
