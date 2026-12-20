import csv
import hashlib
from pathlib import Path
import tempfile
import unittest

import delivery


def write_tsv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


class DeliveryAuditTests(unittest.TestCase):
    def fixture(self, base):
        root = base / "product"
        table_dir = root / "04 交接与复核" / "目录"
        table_dir.mkdir(parents=True)
        content = b"registered artifact\n"
        artifact = root / "artifact.txt"
        artifact.write_bytes(content)
        rules = [{"索引": f"D{i:02}", "文件类别": f"类别{i}", "交卷边界": "预审齐件",
                  "验收动作": "需独立复审"} for i in range(1, 24)]
        pages = [{"索引": "D01", "印件": "artifact.txt", "页序": "1", "本册页数": "1", "图号或文件号": "F1",
                  "文件组状态": "预审齐件", "签发": "未签发 / HOLD", "印件SHA256": hashlib.sha256(content).hexdigest()}]
        files = [{"相对根目录位置": "artifact.txt", "字节": str(len(content)),
                  "SHA256": hashlib.sha256(content).hexdigest()}]
        write_tsv(table_dir / delivery.RULES, list(delivery.REQUIRED[delivery.RULES]), rules)
        write_tsv(table_dir / delivery.PAGES, list(delivery.REQUIRED[delivery.PAGES]), pages)
        write_tsv(table_dir / delivery.FILES, list(delivery.REQUIRED[delivery.FILES]), files)
        return root, table_dir

    def test_success_writes_summary_without_interpreting_approval(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root, table_dir = self.fixture(base)
            out = base / "audit"
            self.assertEqual(delivery.run(table_dir, out), 0)
            report = (out / "report.md").read_text(encoding="utf-8")
            self.assertIn("未签发 / HOLD=1", report)
            self.assertIn("不证明工程正确", report)
            self.assertEqual(len((out / "classes.tsv").read_text().splitlines()), 24)
            self.assertTrue((root / "artifact.txt").is_file())

    def test_mismatch_is_reported_and_returns_two(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root, table_dir = self.fixture(base)
            (root / "artifact.txt").write_bytes(b"changed")
            out = base / "audit"
            self.assertEqual(delivery.run(table_dir, out), 2)
            self.assertIn("HASH_MISMATCH", (out / "diagnostics.tsv").read_text())

    def test_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root, table_dir = self.fixture(base)
            (base / "outside.txt").write_text("x")
            files = [{"相对根目录位置": "../outside.txt", "字节": "1", "SHA256": hashlib.sha256(b"x").hexdigest()}]
            write_tsv(table_dir / delivery.FILES, list(delivery.REQUIRED[delivery.FILES]), files)
            checked, problems = delivery.check_files(files, root)
            self.assertFalse(checked)
            self.assertIn("路径越出产品根目录", problems[0])

    def test_inventory_page_drift(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            _, directory = self.fixture(base)
            path = directory / delivery.PAGES
            for key, value in (("印件SHA256", "a" * 64), ("本册页数", "2"), ("文件组状态", "通过")):
                rows = delivery.read_tsv(path, delivery.REQUIRED[delivery.PAGES])
                original = rows[0].copy()
                rows[0][key] = value
                write_tsv(path, list(original), rows)
                self.assertEqual(delivery.run(directory, base / key), 2)
                write_tsv(path, list(original), [original])
            write_tsv(path, list(original), [original, original])
            with self.assertRaises(delivery.AuditError):
                delivery.run(directory, base / "duplicate")

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            _, table_dir = self.fixture(base)
            out = base / "existing"
            out.mkdir()
            marker = out / "keep"
            marker.write_text("untouched")
            with self.assertRaises(FileExistsError):
                delivery.run(table_dir, out)
            self.assertEqual(marker.read_text(), "untouched")


if __name__ == "__main__":
    unittest.main()
