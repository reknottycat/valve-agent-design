"""Issue 47 experiment only. No user workspace, registered skills or engineering output."""
import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRAMEWORK = HERE.parents[1]
sys.path[:0] = [str(HERE), str(FRAMEWORK / "tools"), str(FRAMEWORK / "foundation/env")]
import command_bridge
import config_impact
import engineering_workflow as wf
import next_action as na


def peak():
    if sys.platform == "darwin" or sys.platform.startswith("linux"):
        import resource
        scale = 1024 if sys.platform == "darwin" else 1
        return [round(resource.getrusage(who).ru_maxrss / scale)
                for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return None


def snapshot(root):
    # A projection for config_impact, never a product configuration or a signed receipt.
    def node(name, depends=(), sha=""):
        return dict(id=name, kind="Evidence", config="trial", evidence=[],
                    depends=list(depends), sha256=sha)

    files = sorted((root / "src").iterdir()) + [root / "build.py"]
    if any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError("invalid input")
    nodes = [node(p.name, sha=na.file_digest(p)) for p in files]
    render_only = ("title", "render.SKILL.md")
    nodes.append(node("compute", [p.name for p in files if p.name not in render_only]))
    nodes.append(node("render", ["compute", *render_only]))
    return nodes


OUTPUTS = ("sum.txt", "length.txt")


def outputs(root):
    return tuple(na.file_digest(p) if p.is_file() and not p.is_symlink() else None
                 for p in (root / name for name in OUTPUTS))


def invoke(root, script, *args):
    receipt = command_bridge.run_command([sys.executable, "-IB", str(script), *args],
                                         cwd=root, timeout=5)
    if receipt["returncode"] != 0 or receipt["timed_out"]:
        raise ValueError(f"{script.name} exit {receipt['returncode']}")
    return receipt["stdout"].strip()


class Trial(unittest.TestCase):
    """A0 always builds, A1 tests the existing impact function, B uses Chain.look."""

    def run_case(self, root, mode, chain_type=None):
        self.root, self.mode, self.last = root, mode, None
        src = root / "src"
        src.mkdir()
        shutil.copyfile(HERE / "build.py", root / "build.py")
        (src / "a.mm").write_text("12")
        (src / "title").write_text("length")
        (src / "SKILL.md").write_text("sum integer millimetres v1")
        (src / "render.SKILL.md").write_text("render title and mm v1")
        (src / "environment").write_text(f"{sys.version} {sys.platform} {platform.machine()}")
        (src / "implementation").write_text(wf.implementation([
            "framework/" + str(p.relative_to(FRAMEWORK)) for p in
            (HERE / "review.py", HERE / "trial.py", Path(na.__file__), Path(wf.__file__),
             Path(config_impact.__file__), Path(command_bridge.__file__))]))
        self.log = root / "calls.log"
        self.log.touch()
        self.chain = chain_type(root, "build.py", ["src/*"], list(OUTPUTS), 5) if chain_type else None
        self.step("cold", ["compute", "render"])
        self.step("hot", ["compute", "render"] if mode == "A0" else [])
        if mode == "A0":
            return

        amount = root / "sum.txt"
        sealed = amount.read_bytes(), amount.stat().st_mtime_ns, amount.stat().st_ino
        title = src / "title"
        title.write_text("distance")
        self.step("title", ["render"] if mode == "A1" else ["compute", "render"])
        (src / "render.SKILL.md").write_text("render title and mm v2")
        self.step("render_skill", ["render"] if mode == "A1" else ["compute", "render"])
        if mode == "A1":
            self.assertEqual(sealed, (amount.read_bytes(), amount.stat().st_mtime_ns, amount.stat().st_ino))

        first = src / "a.mm"
        old = first.stat()
        first.write_text("13")
        os.utime(first, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.assertEqual(old.st_mtime_ns, first.stat().st_mtime_ns)
        self.step("same_mtime")
        extra = src / "b.mm"
        extra.write_text("2")
        self.step("add")
        extra.rename(root / "removed.mm")
        self.step("remove")
        for name in ("environment", "SKILL.md", "build.py"):
            with (root / name if name == "build.py" else src / name).open("a") as out:
                out.write("\n# v2\n")
            self.step(name)
        amount.rename(root / "held.txt")
        self.step("missing")
        (root / "length.txt").write_text("stale")
        self.step("tamper", ["render"] if mode == "A1" else ["compute", "render"])
        for fault in ("fail", "drift", "wrong"):
            title.write_text(fault)
            with self.assertRaisesRegex(ValueError, {"fail": "build.py exit 7|Build exited with status 7",
                                                    "drift": "input drift|changed during the build",
                                                    "wrong": "review.py exit 1"}[fault]):
                self.run_once()
            self.assertIsNone(self.last)
            print(mode, fault, "REJECT")
            title.write_text("distance")
            self.step("recover_" + fault)
        # A fresh synthetic result still cannot satisfy the unmodified workflow gate.
        with self.assertRaisesRegex(FileNotFoundError, "start.sha256"):
            wf.check_case(root)
        (root / "case").mkdir()
        for name in ("route.tsv", "request.md", "implementation.sha256", "instructions.md",
                     "consult.tsv", "case/main.md"):
            (root / name).write_text("synthetic")
        (root / "start.sha256").write_text(wf.manifest(root))
        (root / "request.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "INPUT_DRIFT"):
            wf.check_case(root)
        print(mode, "WF-001 missing intake + changed manifest REJECT")

    def run_once(self):
        root = self.root
        prior, self.last = self.last, None  # even post-build review failure revokes reuse
        before = snapshot(root)
        current = outputs(root)
        identity = na.digest(json.dumps(before, sort_keys=True))
        key = na.action_key("47", "trial", "mm", "render", identity, "v1", "document")
        if self.chain:
            from studio.common import StudioError
            try:
                self.chain.look(force=prior is None)
            except StudioError as error:
                raise ValueError(str(error)) from error
        elif self.mode == "A0" or prior is None:
            invoke(root, root / "build.py")
        else:
            old, previous, old_key = prior
            affected = config_impact.impact(old, before, changed=[
                stage for stage, a, b in zip(("compute", "render"), previous, current) if a != b])
            if "compute" in affected:
                invoke(root, root / "build.py")
            elif "render" in affected:
                invoke(root, root / "build.py", "render")
            elif key != old_key or before != old:
                raise ValueError("unmapped change")
        if before != snapshot(root):
            raise ValueError("input drift")
        checked = outputs(root)
        self.assertEqual(invoke(root, HERE / "review.py"), "review")
        if None in checked or checked != outputs(root) or before != snapshot(root):
            raise ValueError("review drift")
        self.last = before, checked, key

    def step(self, label, expected=("compute", "render")):
        offset = len(self.log.read_text().splitlines())
        start = time.perf_counter_ns()
        self.run_once()
        elapsed = (time.perf_counter_ns() - start) / 1e6
        calls = self.log.read_text().splitlines()[offset:]
        self.assertEqual(calls, list(expected), label)
        _, hashes, key = self.last
        print(self.mode, label, f"{elapsed:.3f}ms", calls + ["review"], key,
              *hashes, "cumulative_peak_KiB", peak())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio", type=Path, help="flat directory of pinned upstream files")
    args = parser.parse_args()
    print("trial", platform.python_version(), sys.platform, platform.machine())
    # Dedicated interpreter. Never let a build or engine inherit caller credentials.
    for name in list(os.environ):
        if name not in ("SystemRoot", "TMPDIR"):
            del os.environ[name]
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        for mode in ("A0", "A1"):
            (root / mode).mkdir()
            Trial().run_case(root / mode, mode)
        if args.studio:
            import studio_probe
            studio_probe.exercise(args.studio, root, Trial)
    print("TRIAL_OK")


if __name__ == "__main__":
    main()
