#!/usr/bin/env python3
"""Recompile the frozen valve-lift propositions and audit their axiom dependencies.

Run with the pinned Lean/Lake binaries on PATH, after fetching locked dependencies.
Exit 0 means the conditional mathematical claims compiled and passed the audit.
It never establishes a physical model, pressure loss, natural lift, or an optimum.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


HERE = Path(__file__).resolve().parent
FROZEN = {
    "Specification.lean": "49893de20905051d50d4e6fee2cd4e68288cbca76bc45c6300f54aa5ba4bb7b9",
    "AxiomAudit.lean": "f77ce1276cc69286f0cc2f1df7f71af18b7fb5a87bc0a9394ce9598f513ed82b",
    "lean-toolchain": "e6930c662006db4d6dc76c651d60a608e4f6a18bcfd53e6b0167d70a125285d5",
    "lakefile.lean": "1a78c909d2b1f150cc8af1f83aa41a8d091a9710cf5eea528dcfc972b272dfb5",
    "lake-manifest.json": "c3f0b9741a21e5dbd9457c0c7f3e565e9514a579530664360e5b4979823eaed7",
}
THEOREMS = {
    "ValveLift.boreArea_positive": "ValveLift.BoreAreaPositive",
    "ValveLift.curtainArea_nonnegative": "ValveLift.CurtainAreaNonnegative",
    "ValveLift.areaRatio_identity": "ValveLift.AreaRatioIdentity",
    "ValveLift.equalArea_threshold": "ValveLift.EqualAreaThreshold",
    "ValveLift.curtainArea_monotone": "ValveLift.CurtainAreaMonotone",
    "ValveLift.equalArea_ratio_one": "ValveLift.EqualAreaRatioOne",
}
ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
SOURCES = tuple(FROZEN) + ("Proofs.lean", "verify.py", "toolchain-provenance.json")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_verification(output: Path, log_path: Path) -> dict:
    """Write a fresh receipt, including failures; never reuse an old pass receipt."""
    output = output.resolve()
    log_path = log_path.resolve()
    protected = {HERE / name for name in SOURCES}
    if output in protected or log_path in protected or output == log_path:
        raise ValueError("Output and log must be distinct from each other and from source files")

    receipt = {
        "schema": "valve-lift-lean-verification/v1",
        "status": "NOT_VERIFIED",
        "scope": "conditional_mathematics_only",
        "physical_validation_status": "NOT_RUN",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": {},
        "frozen_specification_sha256": FROZEN["Specification.lean"],
        "allowed_axioms": sorted(ALLOWED_AXIOMS),
        "commands": [],
        "dependencies": [],
        "theorems": [],
        "errors": [],
    }
    logs: list[str] = []

    def command(argv: list[str], timeout: int = 180) -> str:
        logs.append("$ " + " ".join(argv) + "\n")
        try:
            proc = subprocess.run(
                argv, cwd=HERE, capture_output=True, text=True,
                timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            receipt["commands"].append({"argv": argv, "exit_code": None})
            raise RuntimeError(f"Command unavailable or timed out: {argv[0]}") from exc
        logs.extend([proc.stdout, proc.stderr, f"[exit_code={proc.returncode}]\n"])
        receipt["commands"].append({"argv": argv, "exit_code": proc.returncode})
        if proc.returncode:
            raise RuntimeError("Command failed: " + " ".join(argv))
        return proc.stdout

    try:
        before = {name: sha256(HERE / name) for name in SOURCES}
        receipt["source_sha256"] = before
        for name, expected in FROZEN.items():
            if before[name] != expected:
                raise ValueError(f"Frozen file hash mismatch: {name}")
        for name in ("Specification.lean", "Proofs.lean", "AxiomAudit.lean"):
            source = (HERE / name).read_text(encoding="utf-8")
            if re.search(r"\b(sorry|sorryAx)\b|(?m:^\s*(axiom|unsafe)\b)", source):
                raise ValueError(f"Forbidden unproved or unsafe declaration: {name}")

        lean_version = command(["lean", "--version"]).strip()
        lake_version = command(["lake", "--version"]).strip()
        if not re.search(r"version 4\.12\.0,", lean_version):
            raise ValueError("Lean version does not match lean-toolchain")
        if "Lean version 4.12.0" not in lake_version:
            raise ValueError("Lake version does not match lean-toolchain")
        receipt["compiler"] = {
            "lean_version": lean_version,
            "lake_version": lake_version,
            "toolchain": (HERE / "lean-toolchain").read_text().strip(),
            "path_executable_sha256": {
                name: sha256(Path(shutil.which(name))) for name in ("lean", "lake")
            },
        }

        manifest = json.loads((HERE / "lake-manifest.json").read_text())
        for package in manifest["packages"]:
            rel = f".lake/packages/{package['name']}"
            commit = command(["git", "-C", rel, "rev-parse", "HEAD"]).strip()
            changes = command(["git", "-C", rel, "status", "--porcelain", "--untracked-files=no"]).strip()
            if commit != package["rev"] or changes:
                raise ValueError(f"Dependency revision or tracked source mismatch: {package['name']}")
            receipt["dependencies"].append({
                "name": package["name"], "url": package["url"],
                "commit": commit, "tracked_sources_clean": True,
            })

        # Erase only this package's compiled objects, so the current sources are
        # recompiled. Locked upstream mathlib cache objects are retained.
        for module in ("Specification", "Proofs", "AxiomAudit"):
            for suffix in (".olean", ".ilean", ".olean.hash", ".trace"):
                (HERE / ".lake" / "build" / "lib" / (module + suffix)).unlink(missing_ok=True)
        command(["lake", "build", "Specification", "Proofs"], timeout=300)
        audit = command(["lake", "env", "lean", "AxiomAudit.lean"])
        found = {}
        for name, axiom_text in re.findall(
            r"'([^']+)' depends on axioms:\s*\[([^\]]*)\]", audit
        ):
            if name in found:
                raise ValueError(f"Duplicate audit record: {name}")
            found[name] = [item.strip() for item in axiom_text.split(",") if item.strip()]
        if set(found) != set(THEOREMS):
            raise ValueError("Axiom audit did not return exactly the six required theorem names")
        for name, obligation in THEOREMS.items():
            if not set(found[name]) <= ALLOWED_AXIOMS:
                raise ValueError(f"Unapproved axiom dependency: {name}")
            receipt["theorems"].append({
                "name": name, "obligation": obligation,
                "kernel_checked": True, "axioms": found[name],
            })
        after = {name: sha256(HERE / name) for name in SOURCES}
        if before != after:
            raise ValueError("Verification inputs changed while the compiler was running")
        if re.search(r"\bsorryAx\b|uses 'sorry'", "".join(logs)):
            raise ValueError("Compiler output contains an unproved declaration")
        receipt["compiled_artifacts_sha256"] = {
            f"{name}.olean": sha256(HERE / ".lake" / "build" / "lib" / f"{name}.olean")
            for name in ("Specification", "Proofs")
        }
        receipt["status"] = "VERIFIED"
    except Exception as exc:
        # A failed run still overwrites the requested receipt, preventing stale
        # success from being mistaken for the result of the most recent check.
        receipt["errors"].append(f"{type(exc).__name__}: {exc}")
    receipt["log"] = {"file": log_path.name}
    output.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("".join(logs), encoding="utf-8")
    receipt["log"]["sha256"] = sha256(log_path)
    output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "verification.receipt.json")
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    log_path = args.log or args.output.with_suffix(".log")
    receipt = run_verification(args.output, log_path)
    print(json.dumps({
        "status": receipt["status"], "theorem_count": len(receipt["theorems"]),
        "scope": receipt["scope"], "errors": receipt["errors"],
    }, ensure_ascii=False))
    return 0 if receipt["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
