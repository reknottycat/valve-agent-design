"""Negative controls for review inventory. These do not constitute engineering acceptance."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from delivery_scope import reconcile, keyed


class Delivery(unittest.TestCase):
    def setUp(self):
        b = dict(名称="泵轴", 单台件数="2", 闭位引用="shaft", 开位引用="shaft", 签审="HOLD")
        d = dict(图号="D", 版本="B", 原模引用="shaft", 图样文件="D", 单页PDF_SHA256="p")
        a = dict(直接引用="shaft", 工程图="D", 模型SHA256="m", 工程图SHA256="d", 预览SHA256="p")
        r = dict(b, 图号="D", 版本="B", 模型SHA256="m", 图纸SHA256="d", 来源版本="A",
                 来源STEP_SHA256="s", 卡号="1/2", 工序或到货次序="粗车、精车", 分工候选="自制",
                 本版工序与复核="重校装夹", 交检与退回="外径", 变更与复用="退刀", 证据="trace",
                 最少补证="实刀", 状态="HOLD", 传值="NO_TRANSFER", 路线类别="自制", CAM状态="未覆盖")
        ref = dict(版本="A", STEP_SHA256="s", 卡号="1/2", 工序或到货次序="粗车、精车", 分工候选="自制")
        self.inputs = [dict(H=v) for v in [b, r, d, a, ref]]
        self.inputs += [dict.fromkeys(("1", "2"), dict(版本="A", 传值="NO_TRANSFER")), "B"]

    def test_non_valve(self):
        self.assertEqual(reconcile(*self.inputs)["关联"], 2)

    def test_missing_whole_route(self):
        self.inputs[1].clear()
        with self.assertRaisesRegex(ValueError, "BOM_ROUTE_MISMATCH"):
            reconcile(*self.inputs)

    def test_lost_card(self):
        del self.inputs[5]["2"]
        with self.assertRaisesRegex(ValueError, "CARD"):
            reconcile(*self.inputs)

    def test_overclaim_and_variants(self):
        for k, v in [("CAM状态", "通过"), ("模型SHA256", "trial"), ("版本", "A"),
                     ("状态", "PASS"), ("单台件数", "1"), ("卡号", "1"), ("最少补证", "")]:
            with self.subTest(field=k):
                self.setUp()
                self.inputs[1]["H"][k] = v
                with self.assertRaises(ValueError):
                    reconcile(*self.inputs)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            keyed([dict(id="1"), dict(id="1")], "id")


class FitRework(unittest.TestCase):
    def test_interchangeability_requires_assembly_limits(self):
        from delivery_scope import fit_limits
        rule = [dict(问题="配合", 单位="mm", 下限="0.204", 上限="0.220",
                     线性组合="1*孔 -1*带", 依据="冻结配对表")]
        parts = [dict(特征=k, 批版="B", 单位="mm", 下限=a, 上限=b, 定位=k)
                 for k, a, b in (("孔","58.200","58.219"), ("带","57.981","58.000"))]
        def compare(rows):
            return fit_limits(rule, rows, "B")["配合"][2]
        self.assertFalse(compare(parts))
        parts[0].update(下限="58.202", 上限="58.210")
        parts[1].update(下限="57.990", 上限="57.998")
        self.assertTrue(compare(parts))
        for bad in (parts[:1], parts + parts, [parts[0], dict(parts[1], 批版="A")],
                    [parts[0], dict(parts[1], 单位="μm")]):
            with self.assertRaises(ValueError):
                compare(bad)


if __name__ == "__main__":
    unittest.main()
