"""Reproducible Node DOM simulation; not real-browser or OS IME validation."""
from pathlib import Path
import shutil
import subprocess
import unittest

class WorkbenchEditorEventsTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node unavailable; UI simulation skipped")
    def test_sse_editors_keep_nodes_and_reject_stale_drafts(self):
        tests = Path(__file__).resolve().parent
        page = tests.parents[1] / "plugins/industrial-workbench/assets/workbench.html"
        subprocess.run(["node", str(tests / "test_workbench_editor_events.cjs"),
                        str(page)], check=True, timeout=15)

if __name__ == "__main__":
    unittest.main()
