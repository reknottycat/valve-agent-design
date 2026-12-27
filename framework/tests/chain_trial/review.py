"""Fresh readback in a separate interpreter, independent of the build and cache."""
import os
from decimal import Decimal
from pathlib import Path

source = Path("src")
values = [p.read_text() for p in source.iterdir() if p.suffix == ".mm"]
if ("TRIAL_CANARY" in os.environ or not values
        or not all(v.isascii() and v.isdecimal() for v in values)):
    raise SystemExit("invalid trial inputs")
expected = sum(map(Decimal, values))
title = (source / "title").read_text()
if (Path("sum.txt").read_bytes() != str(expected).encode()
        or Path("length.txt").read_bytes() != f"{title} {expected} mm\n".encode()):
    raise SystemExit("independent readback failed")
print("review")
