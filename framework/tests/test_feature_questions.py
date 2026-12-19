"""Neutral counterexamples for recovering candidate interfaces from a register."""
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from feature_questions import scan
from transition_review import Section
import study_gate as gate

TABLE = """parameter,value,unit,source_class
units,mm,mm,s
outer_z,"[0, 20]",mm,s
outer_ID,6,mm,s
outer_OD,11,mm,s
one_z,"[3, 5]",mm,s
one_ID,5,mm,s
one_OD,7,mm,s
one_gap,0.2,mm,s
bay_z,"[2, 8]",mm,s
bay_D,8,mm,s
one_other_closed_z,"[5, 6]",mm,s
one_other_OD,6.1,mm,s
"""
# 'one_other' may be another feature of the same item, or a separate part.


def messages(text):
    return "\n".join(scan(text))


class TestRegister(unittest.TestCase):
    def test_find_without_product_or_prescribed_roles(self):
        for base in (TABLE, TABLE.replace("one", "X").replace("outer", "inner").replace("bay", "p")):
            head, *rest = base.splitlines()
            for data in (base, "\n".join((head, *reversed(rest)))):
                screen = messages(data)
                self.assertIn("CHECK_TRANSIT", screen)
                self.assertIn("CHECK_GAP_MEANING", screen)
                self.assertIn("CHECK_FACE_DIRECTION", screen)
                self.assertNotIn("CHECK_ENDS_BEFORE_PASSAGE", screen)

    def test_no_invented_gap_or_seat(self):
        self.assertNotIn("CHECK_GAP_MEANING", messages(TABLE.replace("one_gap", "q_unknown")))
        record = TABLE.replace("bay_D,8", "bay_D,6")
        self.assertNotIn("CHECK_TRANSIT", messages(record))
        self.assertIn("CHECK_NESTING", messages(record))
        self.assertNotIn("CHECK_TRANSIT", messages(TABLE.replace("outer_ID,6", "outer_ID,9")))
        self.assertNotIn("CHECK_TRANSIT", messages(TABLE.replace("[2, 8]", "[6, 8]")))

    def test_shared_prefix_is_not_shared_owner(self):
        a = Section("parent", "one", 3, 5, 5, 7, None, ("E01",))
        b = Section("parent", "one_other", 5, 6, 0, Decimal("6.1"), None, ("E01",))
        self.assertIn("CHECK_FACE_DIRECTION", messages(TABLE))
        mapped = list(scan(TABLE, [a, b]))
        self.assertTrue(any("SAME_DECLARED_OWNER" in v for v in mapped))
        self.assertFalse(any("CHECK_FACE_DIRECTION" in v for v in mapped))
        for text, items in [(TABLE, [a, a, b]), (TABLE.replace("6.1", "6.2"), [a, b])]:
            self.assertTrue(any("CHECK_FACE_DIRECTION" in v for v in scan(text, items)))

    def test_reject_ambiguous_register(self):
        for text in [TABLE.replace("units,mm", "units,inch"), TABLE + "one_D,7,mm,s\n",
                     TABLE.replace("one_OD,7,mm", "one_OD,7,m"),
                     TABLE.replace("one_OD,7", "one_OD,NaN"),
                     TABLE.replace("[2, 8]", "[8, 2]"), TABLE + 'one_closed_z,"[3, 5]",mm,s\n',
                     TABLE.replace("one_ID,5", "one_ID,8"), TABLE.replace("one_gap,0.2", "one_gap,-1"),
                     TABLE.replace("bay_D,8,mm,s", "bay_D,8,mm,x")]:
            with self.assertRaises(ValueError):
                messages(text)

    def test_question_generation_is_only_for_screened_formal_input(self):
        sample = {"dimensions.csv": TABLE, "main.md": "E01 identity and evidence",
                  "focus.tsv": gate.coverage.FOCUS + "\nmap\tp\tq\tr\t-\tE01\tcheck continuity",
                  "links.tsv": gate.coverage.LINKS + "\nnormal\tp\tq\tseen\tE01\tnominal",
                  "study.md": "investigate [E01]"}
        self.assertFalse(gate.evaluate("B", sample, screen=False))
        self.assertTrue(any("CHECK_TRANSIT" in m for m in gate.evaluate("B", sample, screen=True)))
        sample["focus.tsv"] = gate.coverage.FOCUS + "\nunknown\t-\t-\t-\t-\tE01\tno model"
        self.assertFalse(any("CHECK_TRANSIT" in m for m in gate.evaluate("B", sample, screen=True)))


if __name__ == "__main__":
    unittest.main()
