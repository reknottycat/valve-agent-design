import unittest
from dataclasses import replace

from revision import RangeCheck, Readback, inspect_revision


class RevisionTest(unittest.TestCase):
    def setUp(self):
        self.basis = RangeCheck("face", "v3", 10.003, (10, 10.014),
                                ("process", "table"), 0.00001)
        self.readback = Readback("face", "v3", 10.003, 10.003, (-.003, .011),
                                 (("table", 10.003), ("process", 10.003)), True)

    def check(self, **kw):
        return inspect_revision(expected=self.basis, observed=replace(self.readback, **kw))

    def test_drift_is_distinct_from_stale_note(self):
        self.assertEqual(self.check(), ())
        self.assertEqual(self.check(deviations=(-.002, .012)), ("LIMITS",))
        self.assertEqual(self.check(texts=(("table", 10.003), ("process", 10.002))),
                         ("TEXT:process",))
        self.assertIn("DIMENSION", self.check(dimension=10.002))
        self.assertIn("GEOMETRY", self.check(geometry=10.001))

    def test_reference_has_no_invented_deviations(self):
        self.basis = replace(self.basis, limits=None)
        self.assertEqual(self.check(), ("UNEXPECTED_LIMITS",))
        self.assertEqual(self.check(deviations=None), ())

    def test_missing_and_wrong_inputs(self):
        self.assertEqual(self.check(revision="v2"), ("WRONG_SOURCE",))
        self.assertEqual(self.check(feature="other"), ("WRONG_SOURCE",))
        self.assertIn("LINK", self.check(linked=1))
        self.assertIn("LIMITS", self.check(deviations=None))
        self.assertIn("LIMITS", self.check(deviations=(float("nan"), .011)))
        self.assertIn("DIMENSION", self.check(dimension=None))
        self.assertIn("TEXT_READ", self.check(texts=None))
        self.assertIn("TEXT_READ", self.check(texts=(("table",),)))
        issues = self.check(texts=(("table", 10.003), ("table", 10.003)))
        self.assertEqual(issues, ("TEXT_ID", "MISSING:process"))
        self.assertIn("TEXT_ID", self.check(texts=(("other", 10.003),)))
        self.assertEqual(inspect_revision(expected=self.basis, observed=None), ("MISSING",))

    def test_invalid_basis_not_accepted(self):
        for changes in (dict(epsilon=.01), dict(target=9.9), dict(target=True),
                        dict(limits=(10.2, 10.1)), dict(text_fields=("x", "x"))):
            with self.subTest(**changes), self.assertRaises(ValueError):
                inspect_revision(expected=replace(self.basis, **changes), observed=self.readback)
