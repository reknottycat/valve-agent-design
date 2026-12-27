"""Fixed test program. Only run in a disposable synthetic workspace."""
import os
import sys
from pathlib import Path

if "TRIAL_CANARY" in os.environ or not Path("src/render.SKILL.md").is_file():
    raise RuntimeError("expected an isolated trial")

source = Path("src")
amount = Path("sum.txt")
with Path("calls.log").open("a") as calls:
    if sys.argv[1:] != ["render"]:
        calls.write("compute\n")
        total = sum(int(p.read_text()) for p in source.glob("*.mm"))
        amount.write_text(str(total))
    calls.write("render\n")
    title = (source / "title").read_text()
    Path("length.txt").write_bytes(f"{title} {amount.read_text()} mm\n".encode())
    # Faults after writes exercise stale files, including a zero-exit bad build.
    if title == "fail":
        sys.exit(7)
    if title == "drift":
        (source / "a.mm").write_text("99")
    if title == "wrong":
        Path("length.txt").write_text("wrong 0 mm\n")
