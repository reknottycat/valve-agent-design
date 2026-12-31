"""Integration test against a real temporary SQLite ledger."""
from pathlib import Path
import contextlib
import json
import subprocess
import sys
import tempfile
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError

PLUGIN = Path(__file__).resolve().parents[2] / "plugins/industrial-workbench"
FOUNDATION = PLUGIN.parents[1] / "foundation"
sys.path.insert(0, str(FOUNDATION / "workflow"))
import task_ledger as ledger

class ServerTests(unittest.TestCase):
    def test_existing_ledger_refresh_and_read_only_routes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "tasks.sqlite"
            with contextlib.closing(ledger.connect(path)) as conn:
                ledger.create_project(conn, "DEMO", "Synthetic")
                ledger.create_iteration(conn, "DEMO", "IT-DEMO-20261230-01")
                ledger.activate_iteration(conn, "IT-DEMO-20261230-01")
                cmd = [sys.executable, "-B", str(PLUGIN / "assets/serve_workbench.py"),
                       "--adapter", str(FOUNDATION / "workflow/workbench_projection.py"),
                       "--db", str(path), "--project", "DEMO", "--offline"]
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    url = proc.stdout.readline().strip()
                    self.assertTrue(url.startswith("http://127.0.0.1:"))
                    with urlopen(url, timeout=5) as response:
                        self.assertIn(b"workbench-snapshot/1", response.read())
                        self.assertEqual(response.headers["Cache-Control"], "no-store")
                    first = json.load(urlopen(url+"snapshot.json", timeout=5))
                    self.assertEqual(first["project_id"], "DEMO")
                    self.assertEqual(first["data_mode"], "OFFLINE_SNAPSHOT")
                    def next_snapshot(stream):
                        for _ in range(12):
                            line = stream.readline()
                            if line.startswith(b"event: snapshot"):
                                data = stream.readline()
                                self.assertTrue(data.startswith(b"data: "))
                                return json.loads(data[6:])
                        self.fail("missing snapshot event")
                    with urlopen(url+"events", timeout=8) as stream:
                        self.assertTrue(stream.headers["Content-Type"].startswith("text/event-stream"))
                        initial = next_snapshot(stream)
                        self.assertEqual(initial["ledger_revision"], first["ledger_revision"])
                        ledger.plan_iteration(conn, "DEMO", "IT-DEMO-20261230-01", ["ENV"])
                        pushed = next_snapshot(stream)
                        self.assertGreater(pushed["ledger_revision"], initial["ledger_revision"])
                    later = json.load(urlopen(url+"snapshot.json", timeout=5))
                    self.assertEqual(pushed["ledger_revision"], later["ledger_revision"])
                    self.assertGreater(later["ledger_revision"], first["ledger_revision"])
                    self.assertEqual(later["agent_presence"], "UNKNOWN")
                    self.assertTrue(later["stages"][2]["tasks"])
                    for request, code in [(url+"unknown",404),
                        (Request(url+"snapshot.json",data=b"{}",method="POST"),405),
                        (Request(url+"snapshot.json",headers={"Host":"example.invalid"}),403)]:
                        with self.assertRaises(HTTPError) as err:
                            urlopen(request, timeout=5)
                        self.assertEqual(err.exception.code,code)
                finally:
                    proc.terminate()
                    proc.wait(timeout=5)
                    proc.stdout.close()
                    proc.stderr.close()

if __name__ == "__main__":
    unittest.main()
