"""Regression for a persisted, partially generated set of turning operations."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from turn_readback import read_saved_turn_paths


class TestSavedTurning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.model = Path(folder.name) / "housing.SLDPRT"
        self.model.write_bytes(b"temporary sample")
        self.source = sha256(self.model.read_bytes()).hexdigest()
        self.log = self.model.with_suffix(".txt")
        tool = ("BOUND_TOOL ICWTurnTool 2.0 1\nNEW_TOOL ICWTurnTool 1 2.0\n"
                "HOLDER_TYPE 2\nTOOL_MATCH 2.0 1.9 0.1 0.1\nOTHER 40 0 0 1 5 7\n"
                "NEW_TOOL ICWTurnTool 1 2.0\nHOLDER_TYPE 2\n")
        self.database = "1" * 64
        self.data = (
            f"COPY M housing.SLDPRT {self.source}\nDB_PIN {self.database}\nDB_TX []\n"
            "REOPEN_MACHINE 3 ICWTurnMachine machine1\n"
            "OP_STATE setup rough (('land',), 3, 98) False True\n"
            "OP_STATE setup finish (('land',), 4, 98) False False\n"
            f"{tool}BEFORE_BATCH 0 True [12] [2.1, 0.1, 2.2]\n"
            f"{tool}BEFORE_BATCH 1 False [] [0, 0, 0]\n"
            f"RECHECK M {self.source} experimental {'9' * 64}\n"
            f"DB_PIN {self.database}\nDB_TX []\nUNIT_END CAM\nEND\n")

    def read(self, data):
        self.log.write_text(data, encoding="utf-8")
        return read_saved_turn_paths(
            self.log, self.model, log_sha=sha256(self.log.read_bytes()).hexdigest(),
            model_sha=self.source, database=self.database, code="M", machine="machine1",
            station=2, geometry=(1.9, 0.1, 0.1), holder=2, orientation=7,
            plan=[("land", 3, 98), ("land", 4, 98)])

    def test_partial(self):
        result = self.read(self.data)
        self.assertEqual([(r[2], r[-1]) for r in result], [(12, "NO_TRANSFER"), (0, "NO_TRANSFER")])

    def test_contradictory_evidence(self):
        for original, changed in [("[12]", "[]"), ("5 7\n", "5 3\n"), ("UNIT_END CAM", ""),
                                  ("1.9", "2.1"), ("OP_STATE setup rough", "OMIT"),
                                  ("DB_TX []", "DB_TX [1]"), ("[0, 0, 0]", "[1, 0, 1]"),
                                  ("land", "other"), ("BEFORE_BATCH 1", "BEFORE_BATCH 0")]:
            with self.subTest(original=original), self.assertRaises(ValueError):
                self.read(self.data.replace(original, changed, 1))
        self.model.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.read(self.data)
