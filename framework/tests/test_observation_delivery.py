"""Open regression tests for the custodian. No evaluation material is used."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools/observation_delivery.py"


def put(path, text):
    path.write_bytes(text.encode("utf-8"))
    return sha256(path.read_bytes()).hexdigest()


class TestCustody(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = d = Path(temp.name)
        self.first, self.source, self.packet = d / "first", d / "raw", d / "packet"
        self.first.mkdir()
        self.source.mkdir()
        h = put(self.first / "first.tsv", "initial frozen submission\n")
        self.fpin = put(self.first / "archive.sha256", h + "  first.tsv\n")
        self.file = self.source / "later.md"
        self.raw = put(self.file, "Observation only. Fixture A is vertical.\n")
        self.row = "demo\tauthor\tupdate\tlater.md\t" + self.raw
        self.head = "case\trole\tstage\tfile\tsha256"
        self.card = d / "scope.tsv"
        self.pin = put(self.card, self.head + "\n" + self.row + "\n")
        self.read = d / "read.tsv"
        self.receipt = self.head + "\tfirst_sha256\n" + self.row + "\t" + self.fpin + "\n"
        put(self.read, self.receipt)

    def check_cli(self, action="issue", ok=False, *args):
        cmd = [sys.executable, "-IB", TOOL, action, "--case", "demo", "--first", self.first,
               "--first-pin", self.fpin, "--source", self.source, "--packet", self.packet,
               "--card", self.card, "--card-pin", self.pin, *args]
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0 if ok else 2, p.stdout + p.stderr)
        self.assertIn("NO_TRANSFER", p.stdout + p.stderr)

    def test_deposit_and_audit(self):
        self.check_cli(ok=True)
        self.assertEqual(list(self.packet.iterdir()), [self.packet / "later.md"])
        self.check_cli("audit", True, "--read-set", self.read)
        self.check_cli()  # a second delivery cannot replace the first
        self.check_cli("audit", False)
        self.check_cli("audit", False, "--read-set", self.card)

    def test_dirty_source_or_changed_first(self):
        put(self.source / "objection.tsv", "derived interpretation")
        self.check_cli()
        self.assertFalse(self.packet.exists())
        self.source.joinpath("objection.tsv").unlink()
        put(self.first / "first.tsv", "post hoc edit")
        self.check_cli()
        self.assertFalse(self.packet.exists())

    def test_counterparty_or_log_on_receipt(self):
        self.check_cli(ok=True)
        for name in ("opponent.py", "interpretation.tsv", "record.log"):
            put(self.read, self.receipt + self.row.replace("later.md", name) + "\t" + self.fpin)
            self.check_cli("audit", False, "--read-set", self.read)

    def test_changed_or_incomplete_receipt(self):
        self.check_cli(ok=True)
        for text in (self.receipt.replace(self.raw, "d" * 64),
                     self.receipt.replace(self.fpin, "d" * 64), self.receipt.splitlines()[0]):
            put(self.read, text)
            self.check_cli("audit", False, "--read-set", self.read)

    def test_no_substitution(self):
        for content in (self.row.replace("author", "reviewer"),
                        self.row.replace("demo", "different"),
                        self.row.replace("later.md", "../later.md"),
                        self.row.replace("update", "first"),
                        self.row.replace("later.md", "record.log")):
            self.pin = put(self.card, self.head + "\n" + content + "\n")
            self.check_cli()
        put(self.card, self.head + "\n" + self.row + "\n")
        self.check_cli()
        self.assertFalse(self.packet.exists())

    def test_no_link_or_unlisted_packet_file(self):
        self.check_cli(ok=True)
        put(self.packet / "record.log", "diagnostic")
        self.check_cli("audit", False, "--read-set", self.read)
        (self.packet / "record.log").unlink()
        (self.packet / "later.md").unlink()
        (self.packet / "later.md").symlink_to(self.file)
        self.check_cli("audit", False, "--read-set", self.read)
