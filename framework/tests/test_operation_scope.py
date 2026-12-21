"""Review-only scope checks on a synthetic bearing housing and its bought bearing."""
import csv
import hashlib
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from operation_scope import audit


class Table:
    """Read-only in-memory stand-in for a TSV path. Exercise the real parser and digest."""
    def __init__(self, name, rows):
        self.name = name
        data = io.StringIO(newline="")
        writer = csv.DictWriter(data, fieldnames=rows[0].keys(), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)
        self.raw = data.getvalue().encode("utf-8-sig")
        self.sha = hashlib.sha256(self.raw).hexdigest()

    def open(self, mode="r", **kwargs):
        stream = io.BytesIO(self.raw)
        return stream if mode == "rb" else io.TextIOWrapper(stream, **kwargs)

    def is_file(self):
        return True


class OperationScope(unittest.TestCase):
    def setUp(self):
        self.cards, self.rows = [], []
        for key, op in (("H-10", "粗镗"), ("H-20", "精镗")):
            fields = dict(工序键=key, 位号="H", 图号="BRG-H", 图版="A", 模型SHA256="a"*64,
                          工序=op, 路线="自制", CAM要求="需核刀路", 状态="HOLD", 传值="NO_TRANSFER")
            self.cards.append(dict(fields, 模型="housing.step", 前序="起点" if key == "H-10" else "H-10",
                                   装夹与基准="底面", 设备="镗床", 刀具或工装="镗杆", 进退与次序="轴向",
                                   余料与目标="孔壁", 切削条件="待试", 量具与交检="内径表",
                                   验证要求="验圆度", 备选与退回="改装夹", 证据键="T"))
            self.rows.append(dict(fields, 关联图号="H", 关联图版="H B", 同件证据="同件配对回放",
                                  核销类别="有操作未证匹配", 候选操作键="setup/1/0", 特征线索="孔",
                                  未覆盖或冲突="未分道", 最小复核="核对余量", 量测交检="内径表",
                                  证据路径="setup/generated.tsv | setup/targets.tsv",
                                  图面联合索引="", CAM副本SHA256="b"*64, 本轮已核销="否"))

    def inputs(self):
        cards = Table("cards", self.cards)
        rows = Table("review", [dict({"工序表SHA256": cards.sha}, **r) for r in self.rows])
        return cards, rows, cards.sha, rows.sha

    def test_shared_clue_remains_open_in_card_order(self):
        self.rows.reverse()
        result = audit(*self.inputs())
        self.assertEqual([r["id"] for r in result], ["H-10", "H-20"])
        for r in result:
            self.assertEqual((r["part"], r["status"], r["boundary"]), ("H", "有操作未证匹配", "NO_TRANSFER"))
            self.assertIn("共享候选 setup/1/0", r["next"])
            self.assertIn("核对余量", r["next"])

    def test_bought_part_needs_receiving_evidence_without_cam(self):
        self.cards, self.rows = self.cards[:1], self.rows[:1]
        for row in (self.cards[0], self.rows[0]):
            row.update(路线="外购", 工序="来料", CAM要求="外购核收")
        self.rows[0].update(同件证据="进货核收", 核销类别="外购核收", CAM副本SHA256="", 候选操作键="",
                            特征线索="", 证据路径="供方规格.tsv", 最小复核="查看批证")
        self.assertEqual(audit(*self.inputs())[0]["next"], "查看批证")
        self.rows[0]["核销类别"] = "量测或试装"
        with self.assertRaisesRegex(ValueError, "UNPROVEN_CLAIM"):
            audit(*self.inputs())

    def test_unsettled_branch_cannot_use_replay_as_final_route(self):
        for row in (self.cards[0], self.rows[0]):
            row.update(路线="自制分支")
        self.rows[0].update(同件证据="路线未定", 核销类别="路线待选", CAM副本SHA256="", 候选操作键="",
                            特征线索="", 证据路径="备选.tsv", 最小复核="比较成品到货与自制")
        self.assertEqual(audit(*self.inputs())[0]["status"], "路线待选")
        self.rows[0]["核销类别"] = "明确未覆盖"
        with self.assertRaisesRegex(ValueError, "UNPROVEN_CLAIM"):
            audit(*self.inputs())

    def test_missing_required_columns_and_unbound_joint_reference(self):
        del self.rows[0]["未覆盖或冲突"]
        del self.rows[1]["未覆盖或冲突"]
        with self.assertRaisesRegex(ValueError, "OPERATION_COLUMNS"):
            audit(*self.inputs())
        self.setUp()
        self.rows[0]["关联图号"] = "H Z"
        with self.assertRaisesRegex(ValueError, "SHEET_MISMATCH"):
            audit(*self.inputs())

    def test_external_pins_and_card_binding(self):
        a, b, sha_a, sha_b = self.inputs()
        for pins in [("", sha_b), (sha_a, "0"*64), (sha_b, sha_a)]:
            with self.assertRaisesRegex(ValueError, "EVIDENCE_CHANGED"):
                audit(a, b, *pins)
        self.rows[0]["工序表SHA256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "MODEL_OR_CARD_SHA"):
            audit(*self.inputs())

    def test_lost_extra_or_duplicate_operation(self):
        for table in (self.rows, self.cards):
            last = table.pop()
            with self.assertRaisesRegex(ValueError, "OPERATION_MISMATCH"):
                audit(*self.inputs())
            table.append(table[0])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                audit(*self.inputs())
            table[-1] = last

    def test_rebound_but_inconsistent_or_premature_claims(self):
        for field, value in (("位号", "Z"), ("图号", "BRG-G"), ("图版", "B"), ("关联图版", "H C"),
                             ("工序", "钻孔"), ("模型SHA256", "f"*64), ("路线", "外购"), ("CAM要求", "非切削"),
                             ("量测交检", "塞规"), ("本轮已核销", "是"), ("核销类别", "已通过"),
                             ("核销类别", "局部回放"), ("核销类别", "明确未覆盖"), ("状态", "PASS"),
                             ("传值", "YES"), ("证据路径", "无"), ("未覆盖或冲突", ""), ("最小复核", " "),
                             ("CAM副本SHA256", ""), ("候选操作键", ""), ("特征线索", ""),
                             ("候选操作键", "other/1/0"), ("候选操作键", "setup/1/0|setup/1/0")):
            with self.subTest(field=field, value=value):
                old = self.rows[0][field]
                self.rows[0][field] = value
                with self.assertRaises(ValueError):
                    audit(*self.inputs())
                self.rows[0][field] = old

    def test_cross_part_borrowing_even_after_rebinding(self):
        for row in (self.rows[1], self.cards[1]):
            row.update(工序键="Z-10", 位号="Z", 图号="BRG-Z", 模型SHA256="d"*64)
        self.cards[1].update(模型="cap.step", 前序="起点")
        self.rows[1].update(关联图号="Z", 关联图版="Z A")
        with self.assertRaisesRegex(ValueError, "BORROWED_CAM"):
            audit(*self.inputs())
        self.rows[1]["CAM副本SHA256"] = "e"*64
        with self.assertRaisesRegex(ValueError, "BORROWED_OPERATION"):
            audit(*self.inputs())


if __name__ == "__main__":
    unittest.main()
