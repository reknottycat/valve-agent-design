"""Open regressions for readback binding. No CAD calls, no modified evidence."""
from collections import Counter
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cam_binding as cam


class TestOperations(unittest.TestCase):
    """A bearing housing with one setup, one hole and two operations."""
    def setUp(self):
        tool = dict(zip(cam.TOOL, ("Drill", "2.0", "1", "10", "55", "0", "None")))
        self.tools = [dict(tool, id="0")]
        self.plan = [dict(set="0", setup="base", index=str(i), name=name, interface="DrillOp",
                          suppressed="False") for i, name in enumerate(("pilot", "finish"))]
        self.ops = [dict(row, **tool, length_raw="0.3", time_raw="0.23", state="POSITIVE", targets="1")
                    for row in self.plan]
        feature = dict(interface="Bore", kind="1", feature="radial", suppressed="False")
        self.features = [dict(feature, setup="0", label="base", index="0")]
        self.targets = [dict(feature, set="0", operation=op["index"], op_name=op["name"], target_index="0")
                        for op in self.ops]

    def check(self, isolated=False, missing=()):
        return cam._raw_operations(self.plan, self.ops, self.tools, self.features, self.targets,
                                   list(missing), isolated=isolated)

    def test_supported_run_and_shared_candidate_have_no_clearance(self):
        rows = self.check()
        self.assertEqual([r["关联特征"] for r in rows], ["radial", "radial"])
        tokens = ["g/0/0", "g/0/1"]
        pairs = {"H": (dict(zip(tokens, rows)), dict.fromkeys(cam.MACHINE, "UNVERIFIED"), "未取证")}
        action = dict(id="H-1", part="H", status="有操作未证匹配", boundary="NO_TRANSFER")
        row = dict(候选操作键="g/0/1|g/0/0", 未覆盖或冲突="夹持待核", 特征线索="radial", 模型SHA256="a"*64,
                   CAM副本SHA256="b"*64, 证据路径="g/generated.tsv")
        refs = Counter({"g/0/0": 2, "g/0/1": 1})
        def bind():
            return cam._bind(action, row, pairs, refs, {}, {})
        receipt = bind()
        self.assertEqual(receipt["shared"], "g/0/0")
        self.assertIn("候选列序", receipt["issues"])
        self.assertLess(receipt["actual"].find("pilot"), receipt["actual"].find("finish"))
        self.assertEqual(receipt["boundary"], "NO_TRANSFER")
        row["特征线索"] = "flange"
        with self.assertRaisesRegex(ValueError, "CAM_WRONG_FEATURE"):
            bind()
        for token in ("another/0/1", "g/0/9"):
            row["候选操作键"] = token
            with self.assertRaisesRegex(ValueError, "CAM_BORROWED_OR_MISSING"):
                bind()

    def test_false_positive_and_nonfinite_values(self):
        for k in ("length_raw", "time_raw", "diameter_raw", "protrusion_raw", "station"):
            for bad in ("0", "", "NaN", "inf", "-inf", "-0.01", "UNREAD"):
                with self.subTest(k=k, bad=bad), patch.dict(self.ops[0], {k: bad}), self.assertRaises(ValueError):
                    self.check()
        with patch.dict(self.tools[0], diameter_raw="NaN"), self.assertRaisesRegex(ValueError, "CAM_NUMBER"):
            self.check()

    def test_no_path_cannot_count_even_with_positive_time(self):
        for op in self.ops:
            op.update(length_raw="0", state="NO_PATH")
        with self.assertRaisesRegex(ValueError, "CAM_NUMBER"):
            self.check()
        with self.assertRaisesRegex(ValueError, "CAM_UNMATCHED"):
            self.check(isolated=True)
        rows = self.check(isolated=True, missing=self.features)
        self.assertEqual([r["state"] for r in rows], ["NO_PATH", "NO_PATH"])
        self.ops[0]["state"] = "POSITIVE"
        with self.assertRaisesRegex(ValueError, "CAM_PATH_STATE"):
            self.check(isolated=True, missing=self.features)

    def test_reordering_and_missing_operation(self):
        self.ops.reverse()
        with self.assertRaisesRegex(ValueError, "CAM_OPERATION_ORDER"):
            self.check()
        self.ops.pop()
        with self.assertRaisesRegex(ValueError, "CAM_OPERATION_COUNT"):
            self.check()

    def test_same_diameter_different_tool_target_and_duplicate_station(self):
        with patch.dict(self.tools[0], protrusion_raw="60"), self.assertRaisesRegex(ValueError, "CAM_TOOL_MISMATCH"):
            self.check()
        with patch.dict(self.targets[0], operation="1"), self.assertRaisesRegex(ValueError, "CAM_TARGET"):
            self.check()
        with patch.dict(self.targets[0], suppressed="True"), self.assertRaisesRegex(ValueError, "CAM_TARGET"):
            self.check()
        self.tools.append(dict(self.tools[0], id="1", station="2"))
        with self.assertRaisesRegex(ValueError, "CAM_TOOL_ID"):
            self.check()

    def test_shape_drift_rejects_equal_face_count(self):
        self.assertFalse(cam._same_readback((100., 50., 4), (100.05, 50., 4)))
        with self.assertRaisesRegex(ValueError, "CAM_NUMBER"):
            cam._shape(("100", "nan", "4"))


# Private-pack replays are retained in the controlled archive only.


class TestTurning(unittest.TestCase):
    def test_reopen_does_not_equal_proof(self):
        from tempfile import TemporaryDirectory
        import process_planning
        self.assertTrue(process_planning.machining("逐道复核工艺卡和实际加工情况"))
        self.assertFalse(process_planning.machining("把工艺卡译成俄文"))
        self.assertFalse(process_planning.machining("不要复核刀具或工艺卡"))
        with TemporaryDirectory() as t:
            path=Path(t)/"log"
            p="0"*64
            db="1"*64
            log=(f"COPY A p.SLDPRT {p}\nDB_PIN {db}\nOPEN p.SLDPRT 0 0\n"
                 "REOPEN_MACHINE 3 ICWTurnMachine M\nFEATURE 1 0 ICWTurnFeature 2 face False\n"
                 "SEGS 1 0 1 3\nSEGMENT 1 0 0 (1., 2., 3.) (1., 2., 4.)\n"
                 "STATIONS 2\nTOOL 0 ICWTurnTool 1.0 1 9.52 None\n"
                 f"RECHECK A {p} experimental {p}\nDB_PIN {db}\nUNIT_END CAM\nEND\n")
            def check(raw):
                path.write_text(raw)
                return cam.read_turn_setup(path,code="A",part="p.SLDPRT",copy_sha=p,
                                           techdb_sha=db,machine="M",log_sha=cam.digest(path))
            result=check(log)
            self.assertEqual(result["status"],"SETUP_ONLY")
            self.assertEqual(result["boundary"],"NO_TRANSFER")
            for bad in (log.replace(db,p,1), log.replace("SEGS 1 0 1","SEGS 1 0 2"),
                        log.replace("STATIONS","TOOL_UNREAD error\nSTATIONS"),
                        log.replace("RECHECK A","RECHECK B"),log.replace("0 0 (1.","0 2 (1."),
                        log.replace("END\n",""),log.replace("1.0 1 9.52","3.0 1 9.52")):
                with self.assertRaises(ValueError):
                    check(bad)


if __name__ == "__main__":
    unittest.main()
