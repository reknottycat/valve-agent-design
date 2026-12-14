#!/usr/bin/env python3
"""Check that reusing the proof for an altered threshold is rejected by Lean."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SOURCE = "negative/IncorrectThreshold.lean"
ARGV = ["lake", "env", "lean", SOURCE]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, default=HERE / "verification.receipt.json")
    parser.add_argument("--output-dir", type=Path, default=HERE)
    args = parser.parse_args()
    receipt = json.loads(args.receipt.read_text())
    if receipt.get("status") != "VERIFIED" or receipt.get("source_sha256", {}).get("Proofs.lean") != sha256(HERE / "Proofs.lean"):
        raise ValueError("A successful receipt for the current proof source is required")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(ARGV, cwd=HERE, capture_output=True, text=True, timeout=180)
    text = "$ " + " ".join(ARGV) + "\n" + proc.stdout + proc.stderr
    text += f"[exit_code={proc.returncode}]\n"
    log = args.output_dir / "negative-check.log"
    log.write_text(text, encoding="utf-8")
    expected_rejection = proc.returncode != 0 and "type mismatch" in text
    result = {
        "schema": "valve-lift-lean-negative-check/v1",
        "status": "EXPECTED_REJECTION" if expected_rejection else "CHECK_FAILED",
        "fault": "Changed the fixed threshold from diameter / 4 to diameter / 3 while reusing the certified proof",
        "command": ARGV,
        "exit_code": proc.returncode,
        "source": SOURCE,
        "source_sha256": sha256(HERE / SOURCE),
        "proof_receipt_sha256": sha256(args.receipt),
        "log": {"file": log.name, "sha256": sha256(log)},
    }
    (args.output_dir / "negative-check.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "compiler_exit_code": proc.returncode}))
    return 0 if expected_rejection else 1


if __name__ == "__main__":
    sys.exit(main())
