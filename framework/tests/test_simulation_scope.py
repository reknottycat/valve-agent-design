import contextlib
import csv
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import simulation_scope as sim
import simulation_research as simr
import research_sources as sources


class SimulationTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.source = self.root / "source.txt"
        self.source.write_text("bearing housing design trial, 12 to 18 N")
        sha = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.plan = "\t".join(sim.NEEDS) + "\nA\tV1\tcold\tload\tN\tdesign\nA\tV1\tcold\tobserved\tN\tphysical\nB\tV1\thot\tk\tW/K\tdesign\n"
        self.data = "\t".join(sim.DATA) + f"\nA\tV1\tcold\tload\tN\tRANGE\t12\t18\tsource.txt\t{sha}\t12 to 18 N\tsensitivity\n"

    def save(self, data):
        (self.root/sim.PLAN).write_text(self.plan)
        (self.root/sim.VALUES).write_text(data)
        (self.root/"simulation.sha256").write_text(hashlib.sha256(Path(sim.__file__).read_bytes()).hexdigest())

    def save_with(self, plan, data, scope=None):
        (self.root/sim.PLAN).write_text(plan)
        (self.root/sim.VALUES).write_text(data)
        path = self.root / sim.SCOPE
        if scope is None:
            if path.exists():
                path.unlink()
        else:
            path.write_text(scope)
        (self.root/"simulation.sha256").write_text(hashlib.sha256(Path(sim.__file__).read_bytes()).hexdigest())

    def save_tables(self, plan_rows, value_rows, scope_rows=None):
        plan = "\t".join(sim.NEEDS) + "\n" + "".join("\t".join(r) + "\n" for r in plan_rows)
        values = "\t".join(sim.DATA) + "\n" + "".join("\t".join(r) + "\n" for r in value_rows)
        scope = None
        if scope_rows is not None:
            scope = ("\t".join(sim.SCOPE_FIELDS) + "\n" +
                     "".join("\t".join(r) + "\n" for r in scope_rows))
        self.save_with(plan, values, scope)

    def value(self, parameter, unit, kind, lower, upper, *, branch="A", revision="V1",
              condition="cold", source="source.txt", anchor=None, rationale="basis"):
        path = self.root / source
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if anchor is None:
            anchor = path.read_text().splitlines()[0]
        return [branch, revision, condition, parameter, unit, kind, str(lower), str(upper),
                source, digest, anchor, rationale]

    def check(self, branch="A", purpose="design"):
        with contextlib.redirect_stdout(io.StringIO()):
            return sim.evaluate(self.root,self.root,branch,"V1",purpose)

    def result(self, branch="A", purpose="design", revision="V1"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.evaluate(self.root, self.root, branch, revision, purpose)
        return rc, out.getvalue()

    def wh27_fixture(self):
        text = ("water 323.15 至 323.15 K\n"
                "thermal_conductivity 12.5 至 12.5 W_mK\n"
                "film 282.023 至 282.023 W_m2K\n"
                "all_k 16/25 角色、81/96 实例\n")
        (self.root / "wh27.txt").write_text(text)
        plan = [
            ["solid_field", "R05Q-MC02", "D50-warm", "water", "K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "thermal_conductivity", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "film", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "all_k", "W_mK", "physical"],
            ["solid_field", "R05Q-MC02", "D50-warm", "solid_h_p", "W_m2K", "physical"],
            ["solid_field", "R05Q-MC02", "D50-warm", "installed_exchange", "W_m2K", "physical"],
            ["solid_field", "R05Q-MC02", "D50-warm", "solid_nodes_Q", "W", "physical"],
        ]
        values = [
            self.value("water", "K", "DESIGN", 323.15, 323.15, branch="solid_field",
                       revision="R05Q-MC02", condition="D50-warm", source="wh27.txt",
                       anchor="water 323.15 至 323.15 K", rationale="WH27/28 S05 等温占位"),
            self.value("thermal_conductivity", "W_mK", "DESIGN", 12.5, 12.5,
                       branch="solid_field", revision="R05Q-MC02", condition="D50-warm",
                       source="wh27.txt", anchor="thermal_conductivity 12.5 至 12.5 W_mK",
                       rationale="WH27/28 S05 等温占位"),
            self.value("film", "W_m2K", "DESIGN", 282.023, 282.023, branch="solid_field",
                       revision="R05Q-MC02", condition="D50-warm", source="wh27.txt",
                       anchor="film 282.023 至 282.023 W_m2K", rationale="WH27/28 S05 等温占位"),
            self.value("all_k", "W_mK", "RANGE", 10, 53.334, branch="solid_field",
                       revision="R05Q-MC02", condition="D50-warm", source="wh27.txt",
                       anchor="16/25 角色、81/96 实例", rationale="WH27/28 研究候选包络"),
        ]
        return plan, values

    def test_isolation_missing_physical_does_not_block_screen(self):
        self.save(self.data)
        self.assertEqual(self.check(),0)
        self.assertEqual(self.check("B"),2)
        self.assertEqual(self.check(purpose="physical"),2)
        self.source.write_text("new source")
        self.assertEqual(self.check(),2)

    def test_invalid_basis_missing_row_and_alias(self):
        for a,b in [("V1","V2"),("cold","warm"),("\tN\t","\tkN\t"),("RANGE","HOLD"),
                    ("RANGE","UNKNOWN"),("18\t","nan\t"),("12\t18","22\t18"),("12 to 18 N","wrong")]:
            self.save(self.data.replace(a,b))
            self.assertEqual(self.check(),2,(a,b))
        with self.assertRaises(ValueError):
            sim.parse(self.plan.encode(),(self.data+self.data.splitlines()[1]).encode())

    def test_normal_entry_and_drift(self):
        repo = self.root / "testrepo"
        tools = repo/"framework/tools"
        tools.mkdir(parents=True)
        for n in ("engineering_workflow","research_consult","drawing_gate","simulation_scope",
                  "research_preflight","research_trace","failure_review","next_action"):
            shutil.copy(TOOLS/(n+".py"), tools)
        self.save(self.data)
        scope = self.root / sim.SCOPE
        scope.write_text("\t".join(sim.SCOPE_FIELDS) + "\n"
                         "A\tV1\tcold\tbearing\tload\tN\tdesign\n")
        run = self.root/"wf"
        order = self.root/"order.md"
        order.write_text("评估轴承座载荷，做热力仿真对照。")
        def cli(*args):
            return subprocess.run([sys.executable,"-IB",tools/"engineering_workflow.py",*args],
                                  capture_output=True,text=True,cwd=self.root)
        out=cli("start",run,order,self.root/sim.PLAN,self.root/sim.VALUES,scope)
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        self.assertIn("SIMULATION_SCOPE FROZEN",out.stdout)
        self.assertTrue((run/sim.SCOPE).is_file())
        self.assertIn("simulation-scope.tsv",(run/"start.sha256").read_text())
        args=["simulation-check",run,"--root",self.root,"--revision","V1","--branch","A","--purpose","design"]
        out=cli(*args)
        self.assertEqual(out.returncode,0,out.stderr)
        self.assertIn("DESIGN_ONLY",out.stdout)
        out=cli("simulation-status",run,"--root",self.root,"--revision","V1","--branch","A")
        self.assertEqual(out.returncode,0,out.stderr)
        rows=list(csv.DictReader(io.StringIO(out.stdout),delimiter="\t"))
        self.assertEqual([r["purpose"] for r in rows],["design","physical"])
        self.assertEqual(rows[0]["status"],"DESIGN_ONLY")
        self.assertIn("observed=MISSING",rows[0]["deferred"])
        self.assertEqual(rows[1]["status"],"BLOCKED")
        self.assertEqual([r["coverage"] for r in rows],["declared","declared"])
        self.assertTrue(all(r["boundary"]=="HOLD NO_TRANSFER" for r in rows))
        (run/sim.PLAN).write_text(self.plan.split("A\tV1\tcold\tobserved")[0])
        self.assertEqual(cli(*args).returncode,2)
        out=cli("start",self.root/"plain",order)
        self.assertIn("SIMULATION_SCOPE PREPARE_INPUTS",out.stdout)
        order.write_text("只修改报告标题")
        out=cli("start",self.root/"edit",order)
        self.assertIn("SKIP",out.stdout)
        self.assertNotIn("SIMULATION_SCOPE",out.stdout)

    def test_physical_keeps_measurement_required_and_range_is_not_evidence(self):
        self.save(self.data)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.evaluate(self.root, self.root, "A", "V1", "design")
        self.assertEqual(rc, 0)
        self.assertIn("DESIGN_ONLY", out.getvalue())
        self.assertIn("deferred=observed=MISSING", out.getvalue())
        self.assertIn("conditional=load", out.getvalue())
        self.assertIn("HOLD NO_TRANSFER", out.getvalue())
        sha = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.save(self.data + f"A\tV1\tcold\tobserved\tN\tRANGE\t0.1\t0.2\tsource.txt\t{sha}\t12 to 18 N\tcandidate\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.evaluate(self.root, self.root, "A", "V1", "design")
        self.assertEqual(rc, 0)
        self.assertIn("deferred=observed=MEASUREMENT_REQUIRED", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.evaluate(self.root, self.root, "A", "V1", "physical")
        self.assertEqual(rc, 2)
        self.assertIn("observed=MEASUREMENT_REQUIRED", out.getvalue())
        self.assertIn("load=ASSUMPTION_NOT_EVIDENCE", out.getvalue())
        self.assertIn("HOLD NO_TRANSFER", out.getvalue())

    def test_wh27_wh28_dual_status_and_post_solve_are_separate(self):
        plan, values = self.wh27_fixture()
        self.save_tables(plan, values)
        rc, text = self.result("solid_field", "design", "R05Q-MC02")
        self.assertEqual(rc, 0)
        self.assertIn("DESIGN_ONLY", text)
        self.assertIn("gaps= deferred=all_k=MEASUREMENT_REQUIRED,solid_h_p=MISSING,"
                      "installed_exchange=MISSING", text)
        self.assertIn("conditional=water,thermal_conductivity,film", text)
        self.assertIn("POST_SOLVE solid_field R05Q-MC02 items=solid_nodes_Q=PENDING", text)
        self.assertNotIn("solid_nodes_Q=MISSING", text)
        rc, text = self.result("solid_field", "physical", "R05Q-MC02")
        self.assertEqual(rc, 2)
        self.assertIn("BLOCKED", text)
        self.assertIn("gaps=all_k=MEASUREMENT_REQUIRED,solid_h_p=MISSING,"
                      "installed_exchange=MISSING", text)
        self.assertIn("POST_SOLVE solid_field R05Q-MC02 items=solid_nodes_Q=PENDING", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.dual(self.root, self.root, "solid_field", "R05Q-MC02")
        self.assertEqual(rc, 0)
        rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual([r["purpose"] for r in rows], ["design", "physical"])
        self.assertEqual(rows[0]["status"], "DESIGN_ONLY")
        self.assertEqual(rows[0]["deferred"],
                         "all_k=MEASUREMENT_REQUIRED,solid_h_p=MISSING,installed_exchange=MISSING")
        self.assertEqual(rows[1]["status"], "BLOCKED")
        self.assertEqual(rows[1]["gaps"],
                         "all_k=MEASUREMENT_REQUIRED,solid_h_p=MISSING,installed_exchange=MISSING")
        self.assertEqual([r["coverage"] for r in rows], ["absent", "absent"])
        self.assertTrue(all(r["boundary"] == "HOLD NO_TRANSFER" for r in rows))

    def test_whole_valve_design_coverage_and_conditional_list(self):
        (self.root / "whole.txt").write_text(
            "water 323.15 K\n"
            "thermal_conductivity 12.5 W_mK\n"
            "film 282.023 W_m2K\n"
            "all_k_design 10 至 53.334 W_mK\n"
            "solid_h_p_design 282.023 W_m2K\n"
            "installed_exchange_design 200 W_m2K\n"
            "zero_strain_T0 323.15 K\n"
            "all_k 16/25 角色、81/96 实例\n")
        plan = [
            ["solid_field", "R05Q-MC02", "D50-warm", "water", "K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "thermal_conductivity", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "film", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "all_k_design", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "solid_h_p_design", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "installed_exchange_design", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "zero_strain_T0", "K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "all_k", "W_mK", "physical"],
            ["solid_field", "R05Q-MC02", "D50-warm", "solid_h_p", "W_m2K", "physical"],
            ["solid_field", "R05Q-MC02", "D50-warm", "installed_exchange", "W_m2K", "physical"],
        ]
        common = dict(branch="solid_field", revision="R05Q-MC02", condition="D50-warm",
                      source="whole.txt")
        values = [
            self.value("water", "K", "DESIGN", 323.15, 323.15, anchor="water 323.15 K", **common),
            self.value("thermal_conductivity", "W_mK", "DESIGN", 12.5, 12.5,
                       anchor="thermal_conductivity 12.5 W_mK", **common),
            self.value("film", "W_m2K", "DESIGN", 282.023, 282.023,
                       anchor="film 282.023 W_m2K", **common),
            self.value("all_k_design", "W_mK", "RANGE", 10, 53.334,
                       anchor="all_k_design 10 至 53.334 W_mK", **common),
            self.value("solid_h_p_design", "W_m2K", "DESIGN", 282.023, 282.023,
                       anchor="solid_h_p_design 282.023 W_m2K", **common),
            self.value("installed_exchange_design", "W_m2K", "DESIGN", 200, 200,
                       anchor="installed_exchange_design 200 W_m2K", **common),
            self.value("zero_strain_T0", "K", "DESIGN", 323.15, 323.15,
                       anchor="zero_strain_T0 323.15 K", **common),
            self.value("all_k", "W_mK", "RANGE", 10, 53.334,
                       anchor="16/25 角色、81/96 实例", **common),
        ]
        scope = [
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "water", "K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "thermal_conductivity", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "film", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "all_k_design", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "solid_h_p_design", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "installed_exchange_design", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "zero_strain_T0", "K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "solid_nodes_Q", "W", "post_solve"],
        ]
        self.save_tables(plan, values, scope)
        rc, text = self.result("solid_field", "design", "R05Q-MC02")
        self.assertEqual(rc, 0)
        self.assertIn("DESIGN_ONLY", text)
        self.assertIn("conditional=water,thermal_conductivity,film,all_k_design,"
                      "solid_h_p_design,installed_exchange_design,zero_strain_T0", text)
        self.assertIn("deferred=all_k=MEASUREMENT_REQUIRED,solid_h_p=MISSING,"
                      "installed_exchange=MISSING", text)
        self.assertIn("POST_SOLVE solid_field R05Q-MC02 items=solid_nodes_Q=PENDING", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sim.dual(self.root, self.root, "solid_field", "R05Q-MC02")
        rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual([r["coverage"] for r in rows], ["declared", "declared"])

    def test_coverage_manifest_fails_closed_for_placeholder_and_missing_values(self):
        plan, values = self.wh27_fixture()
        scope = [
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "water", "K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "thermal_conductivity", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "film", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "all_k_design", "W_mK", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "solid_h_p_design", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "installed_exchange_design", "W_m2K", "design"],
            ["solid_field", "R05Q-MC02", "D50-warm", "WH25-28-whole-valve", "zero_strain_T0", "K", "design"],
        ]
        self.save_tables(plan, values, scope)
        rc, text = self.result("solid_field", "design", "R05Q-MC02")
        self.assertEqual(rc, 2)
        self.assertIn("BLOCKED", text)
        for parameter in ("all_k_design", "solid_h_p_design",
                          "installed_exchange_design", "zero_strain_T0"):
            self.assertIn(parameter + "=DESIGN_COVERAGE_PLAN_MISSING", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.dual(self.root, self.root, "solid_field", "R05Q-MC02")
        self.assertEqual(rc, 2)
        rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual([r["status"] for r in rows], ["BLOCKED", "BLOCKED"])
        self.assertEqual([r["coverage"] for r in rows], ["incomplete", "incomplete"])
        # A declared design row exists, but its values row is absent.
        plan2 = plan + [["solid_field", "R05Q-MC02", "D50-warm", "all_k_design", "W_mK", "design"]]
        self.save_tables(plan2, values, scope)
        rc, text = self.result("solid_field", "design", "R05Q-MC02")
        self.assertEqual(rc, 2)
        self.assertIn("all_k_design=DESIGN_COVERAGE_VALUES_MISSING", text)
        # Same parameter name cannot be reused as both design and physical.
        scope_reuse = [r for r in scope if r[4] != "all_k_design"]
        scope_reuse.append(["solid_field", "R05Q-MC02", "D50-warm",
                            "WH25-28-whole-valve", "all_k", "W_mK", "design"])
        self.save_tables(plan, values, scope_reuse)
        rc, text = self.result("solid_field", "design", "R05Q-MC02")
        self.assertEqual(rc, 2)
        self.assertIn("all_k=DESIGN_COVERAGE_NOT_DESIGN", text)

    def test_coverage_context_units_duplicates_and_drift_fail_closed(self):
        (self.root / "s.txt").write_text("water 323.15 K\nall_k 10 to 53.334 W_mK\n")
        plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "all_k", "W_mK", "physical"],
        ]
        values = [self.value("water", "K", "DESIGN", 323.15, 323.15, source="s.txt",
                             anchor="water 323.15 K")]
        scope = [["A", "V2", "cold", "whole", "water", "K", "design"]]
        self.save_tables(plan, values, scope)
        rc, text = self.result()
        self.assertEqual(rc, 2)
        self.assertIn("water=DESIGN_COVERAGE_MISMATCH", text)
        scope_unit = [["A", "V1", "cold", "whole", "water", "W", "design"]]
        self.save_tables(plan, values, scope_unit)
        rc, text = self.result()
        self.assertEqual(rc, 2)
        self.assertIn("water=DESIGN_COVERAGE_MISMATCH", text)
        # Manifest duplicates, plan duplicates and broken source hashes remain fail-closed.
        duplicate_scope = scope_unit + scope_unit
        scope_raw = ("\t".join(sim.SCOPE_FIELDS) + "\n" +
                     "".join("\t".join(r) + "\n" for r in duplicate_scope))
        with self.assertRaises(ValueError) as raised:
            sim.scope_table(scope_raw.encode())
        self.assertIn("SIMULATION_SCOPE_DUPLICATE_OR_BAD_KEY", str(raised.exception))
        with self.assertRaises(ValueError) as raised:
            sim.parse(("\t".join(sim.NEEDS) + "\n" +
                       "".join("\t".join(r) + "\n" for r in plan + [plan[0]])).encode(),
                      ("\t".join(sim.DATA) + "\n" + "\t".join(values[0]) + "\n").encode())
        self.assertIn("SIMULATION_DUPLICATE_OR_BAD_KEY", str(raised.exception))
        broken = [row[:] for row in values]
        broken[0][9] = "0" * 64
        self.save_tables(plan, broken)
        rc, text = self.result()
        self.assertEqual(rc, 2)
        self.assertIn("water=SOURCE_DRIFT", text)

    def test_physical_measured_gate_and_post_solve_pending(self):
        plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "k_design", "W_mK", "design"],
            ["A", "V1", "cold", "all_k", "W_mK", "physical"],
            ["A", "V1", "cold", "solid_nodes_Q", "W", "physical"],
        ]
        values = [
            self.value("water", "K", "DESIGN", 323.15, 323.15),
            self.value("k_design", "W_mK", "REQUIREMENT", 10, 10),
            self.value("all_k", "W_mK", "MEASURED", 53.334, 53.334),
        ]
        self.save_tables(plan, values)
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 0)
        self.assertIn("DESIGN_ONLY", text)
        self.assertIn("POST_SOLVE A V1 items=solid_nodes_Q=PENDING", text)
        rc, text = self.result(purpose="physical")
        self.assertEqual(rc, 0)
        self.assertIn("EVIDENCE_REVIEW_ONLY", text)
        self.assertIn("gaps=", text)
        self.assertIn("POST_SOLVE A V1 items=solid_nodes_Q=PENDING", text)
        # Physical rows still require MEASURED; DESIGN/RANGE are not evidence.
        for kind, lo, hi in (("DESIGN", 53.334, 53.334), ("RANGE", 10, 53.334)):
            changed = [row[:] for row in values]
            changed[2] = self.value("all_k", "W_mK", kind, lo, hi)
            self.save_tables(plan, changed)
            rc, text = self.result(purpose="physical")
            self.assertEqual(rc, 2)
            self.assertIn("all_k=MEASUREMENT_REQUIRED", text)
            rc, text = self.result(purpose="design")
            self.assertEqual(rc, 0)
            self.assertIn("deferred=all_k=MEASUREMENT_REQUIRED", text)
        # Physical purpose rejects RANGE on design rows as well.
        changed = [row[:] for row in values]
        changed[1] = self.value("k_design", "W_mK", "RANGE", 10, 53.334)
        self.save_tables(plan, changed)
        rc, text = self.result(purpose="physical")
        self.assertEqual(rc, 2)
        self.assertIn("k_design=ASSUMPTION_NOT_EVIDENCE", text)
        # A design row cannot be silently swallowed by the built-in post-solve name list.
        post_plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "solid_nodes_Q", "W", "design"],
        ]
        self.save_tables(post_plan, [self.value("water", "K", "DESIGN", 323.15, 323.15)])
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 2)
        self.assertIn("BLOCKED", text)
        self.assertIn("solid_nodes_Q=POST_SOLVE_NAME_RENAME_OR_DECLARE", text)
        self.assertNotIn("POST_SOLVE A V1 items=solid_nodes_Q", text)

    def test_manifest_post_solve_cannot_reclassify_plan_row(self):
        plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "all_k", "W_mK", "physical"],
            ["A", "V1", "cold", "probe", "N", "physical"],
            ["A", "V1", "cold", "solid_nodes_Q", "W", "physical"],
        ]
        values = [
            self.value("water", "K", "DESIGN", 323.15, 323.15),
            self.value("all_k", "W_mK", "RANGE", 10, 53.334),
            self.value("probe", "N", "MEASURED", 12, 12),
        ]
        scope = [
            ["A", "V1", "cold", "whole", "water", "K", "design"],
            ["A", "V1", "cold", "whole", "all_k", "W_mK", "post_solve"],
        ]
        self.save_tables(plan, values, scope)
        rc, text = self.result(purpose="physical")
        self.assertEqual(rc, 2)
        self.assertIn("BLOCKED", text)
        self.assertIn("all_k=MEASUREMENT_REQUIRED", text)
        self.assertNotIn("all_k=PENDING", text)
        self.assertIn("POST_SOLVE A V1 items=solid_nodes_Q=PENDING", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.dual(self.root, self.root, "A", "V1")
        self.assertEqual(rc, 2)
        rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual([r["coverage"] for r in rows], ["conflict", "conflict"])
        self.assertEqual(rows[1]["status"], "BLOCKED")
        self.assertIn("all_k=MEASUREMENT_REQUIRED", rows[1]["gaps"])
        self.assertNotIn("all_k=PENDING", rows[1]["post_solve"])
        self.assertIn("all_k=DESIGN_COVERAGE_POST_SOLVE_IN_PLAN", rows[0]["gaps"])
        # Manifest role=post_solve also cannot swallow a plan design row.
        design_plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "probe", "N", "design"],
        ]
        design_scope = [
            ["A", "V1", "cold", "whole", "water", "K", "design"],
            ["A", "V1", "cold", "whole", "probe", "N", "post_solve"],
        ]
        self.save_tables(design_plan, [self.value("water", "K", "DESIGN", 323.15, 323.15)],
                         design_scope)
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 2)
        self.assertIn("probe=DESIGN_COVERAGE_POST_SOLVE_IN_PLAN", text)
        self.assertNotIn("DESIGN_ONLY", text)
        # Even a legacy built-in physical post-solve row cannot be reclassified by the manifest.
        legacy_plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "all_k", "W_mK", "physical"],
            ["A", "V1", "cold", "solid_nodes_Q", "W", "physical"],
        ]
        legacy_values = [
            self.value("water", "K", "DESIGN", 323.15, 323.15),
            self.value("all_k", "W_mK", "MEASURED", 53.334, 53.334),
        ]
        legacy_scope = [
            ["A", "V1", "cold", "whole", "water", "K", "design"],
            ["A", "V1", "cold", "whole", "solid_nodes_Q", "W", "post_solve"],
        ]
        self.save_tables(legacy_plan, legacy_values, legacy_scope)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.dual(self.root, self.root, "A", "V1")
        self.assertEqual(rc, 2)
        rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual([r["status"] for r in rows], ["BLOCKED", "EVIDENCE_REVIEW_ONLY"])
        self.assertEqual([r["coverage"] for r in rows], ["conflict", "conflict"])
        self.assertIn("solid_nodes_Q=DESIGN_COVERAGE_POST_SOLVE_IN_PLAN", rows[0]["gaps"])
        self.assertEqual(rows[1]["gaps"], "")
        self.assertIn("solid_nodes_Q=PENDING", rows[1]["post_solve"])

    def test_design_row_with_post_solve_name_fails_closed(self):
        plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "energy_residual", "W", "design"],
        ]
        values = [self.value("water", "K", "DESIGN", 323.15, 323.15)]
        self.save_tables(plan, values)
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 2)
        self.assertIn("BLOCKED", text)
        self.assertIn("energy_residual=POST_SOLVE_NAME_RENAME_OR_DECLARE", text)
        self.assertNotIn("DESIGN_ONLY", text)
        self.assertNotIn("POST_SOLVE A V1 items=energy_residual", text)
        scope = [
            ["A", "V1", "cold", "whole", "water", "K", "design"],
            ["A", "V1", "cold", "whole", "energy_residual", "W", "design"],
        ]
        self.save_tables(plan, values, scope)
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 2)
        self.assertIn("energy_residual=DESIGN_COVERAGE_VALUES_MISSING", text)
        values2 = values + [self.value("energy_residual", "W", "DESIGN", 0.01, 0.01)]
        self.save_tables(plan, values2, scope)
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 0)
        self.assertIn("DESIGN_ONLY", text)
        self.assertIn("conditional=water,energy_residual", text)
        self.assertNotIn("POST_SOLVE", text)

    def test_coverage_errors_only_block_design_not_physical(self):
        plan = [
            ["A", "V1", "cold", "water", "K", "design"],
            ["A", "V1", "cold", "all_k", "W_mK", "physical"],
        ]
        values = [
            self.value("water", "K", "DESIGN", 323.15, 323.15),
            self.value("all_k", "W_mK", "MEASURED", 53.334, 53.334),
        ]
        scope = [
            ["A", "V1", "cold", "whole", "water", "K", "design"],
            ["A", "V1", "cold", "whole", "all_k_design", "W_mK", "design"],
            ["A", "V1", "cold", "whole", "solid_nodes_Q", "W", "post_solve"],
        ]
        self.save_tables(plan, values, scope)
        rc, text = self.result(purpose="design")
        self.assertEqual(rc, 2)
        self.assertIn("all_k_design=DESIGN_COVERAGE_PLAN_MISSING", text)
        rc, text = self.result(purpose="physical")
        self.assertEqual(rc, 0)
        self.assertIn("EVIDENCE_REVIEW_ONLY", text)
        self.assertNotIn("DESIGN_COVERAGE", text)
        self.assertIn("POST_SOLVE A V1 items=solid_nodes_Q=PENDING", text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = sim.dual(self.root, self.root, "A", "V1")
        self.assertEqual(rc, 2)
        rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual([r["status"] for r in rows], ["BLOCKED", "EVIDENCE_REVIEW_ONLY"])
        self.assertEqual([r["coverage"] for r in rows], ["incomplete", "incomplete"])
        self.assertIn("all_k_design=DESIGN_COVERAGE_PLAN_MISSING", rows[0]["gaps"])
        self.assertEqual(rows[1]["gaps"], "")


class SimulationResearch(unittest.TestCase):
    """Read-only simulation_research mapping against a disposable WF-001 ledger."""

    TOOL_NAMES = ("research_trace", "research_preflight", "engineering_workflow",
                  "research_consult", "association_study", "next_action", "failure_review",
                  "consult_budget", "research_sources", "research_providers", "research_actions",
                  "research_scope", "research_originals", "scientific_research",
                  "simulation_scope", "simulation_research", "drawing_gate")

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.repo = self.root / "repo"
        tools = self.repo / "framework/tools"
        tools.mkdir(parents=True)
        for name in self.TOOL_NAMES:
            shutil.copyfile(TOOLS / (name + ".py"), tools / (name + ".py"))
        (self.repo / "framework/standards").mkdir(parents=True)
        shutil.copyfile(TOOLS.parent / "standards/standards_adapter.py",
                        self.repo / "framework/standards/standards_adapter.py")
        shutil.copytree(TOOLS.parents[1] / ".agents", self.repo / ".agents")
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.tools = tools
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        (self.evidence / "source.txt").write_text("bearing housing design trial, 12 to 18 N")
        self.sha = hashlib.sha256((self.evidence / "source.txt").read_bytes()).hexdigest()
        self.plan = ("branch\trevision\tcondition\tparameter\tunit\trequired_for\n"
                     "A\tV1\tcold\tload\tN\tdesign\n"
                     "A\tV1\tcold\tmissing\tN\tdesign\n"
                     "A\tV1\tcold\tobserved\tN\tphysical\n"
                     "B\tV1\thot\tk\tW/K\tdesign\n")
        self.inputs = ("branch\trevision\tcondition\tparameter\tunit\tkind\tlower\tupper\t"
                       "source\tsha256\tanchor\trationale\n"
                       f"A\tV1\tcold\tload\tN\tRANGE\t12\t18\tsource.txt\t{self.sha}\t12 to 18 N\tsensitivity\n")
        self.library_dir = self.root / "lib"
        self.library_dir.mkdir()
        (self.library_dir / "doc.txt").write_text("unrelated neutral notice text")
        self.library = self.root / "library.tsv"
        sources.register(self.library, [(self.library_dir, "R1", None)])
        self.topics = self.root / "topics.tsv"
        self.topics.write_text("parameter\tquery\nmissing\tbearing load\n")
        self.order = "评估轴承座载荷，做热力仿真对照。"

    def cli(self, tool, *args):
        return subprocess.run([sys.executable, "-IB", str(self.tools / tool), *map(str, args)],
                              capture_output=True, text=True, cwd=self.root)

    def plan_files(self, plan=None, inputs=None):
        p = self.root / "simulation-plan.tsv"
        v = self.root / "simulation-inputs.tsv"
        p.write_text(plan if plan is not None else self.plan)
        v.write_text(inputs if inputs is not None else self.inputs)
        return p, v

    def start(self, name, decision, *, text=None, why="", plan=None, inputs=None):
        order = self.root / f"order-{name}.md"
        order.write_text(text if text is not None else self.order)
        p, v = self.plan_files(plan, inputs)
        args = ["start", self.root / name, order, p, v, "--decision", decision]
        if why:
            args += ["--why", why]
        return self.cli("engineering_workflow.py", *args)

    def consult(self, name):
        lines = (self.root / name / "consult.tsv").read_text().splitlines()
        return dict(zip(lines[0].split("\t"), lines[1].split("\t")))

    def ledger(self, name):
        key = self.consult(name)["key"]
        directory = self.repo / ".git/wf001-consult" / key
        rows = list(csv.DictReader((directory / "consult-budget.tsv").read_text().splitlines(),
                                   delimiter="\t"))
        return directory, rows

    def advise(self, name, *, purpose="design", branch="A"):
        p = self.cli("simulation_research.py", self.root / name, "--root", self.evidence,
                     "--revision", "V1", "--branch", branch, "--purpose", purpose,
                     "--library", self.library, "--topics", self.topics)
        rows = list(csv.DictReader(io.StringIO(p.stdout), delimiter="\t"))
        return p, rows

    @staticmethod
    def snapshot(directory):
        return {p.name: p.read_bytes() for p in sorted(directory.iterdir()) if p.is_file()}

    def seal(self, name, results, *, i=1, tamper=None):
        """Write a sealed round receipt for the given (status, method) rows."""
        folder = self.root / name
        directory = self.ledger(name)[0]
        out = folder / f"research-{i}"
        out.mkdir(exist_ok=True)
        body = "id\tnode\tmethod\tstatus\torigin\tsha256\tlocation\tversion\tnote\n"
        for n, (status, method) in enumerate(results, 1):
            body += f"R{i}-E{n}\tNode\t{method}\t{status}\t-\t-\t-\t-\t{status}\n"
        (out / "results.tsv").write_text(body)
        manifest = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                           for p in sorted(out.iterdir()) if p.name != "receipt.sha256")
        (out / "receipt.sha256").write_text(manifest)
        pin = "a" * 64
        (folder / "first.pin").write_text(pin + "\n")
        (directory / f"r{i}.attempt").write_text(pin)
        digest = hashlib.sha256((out / "receipt.sha256").read_bytes()).hexdigest()
        (directory / f"r{i}.research").write_text(tamper or digest)
        return directory

    def test_advice_maps_resume_basis_stop_and_stays_read_only(self):
        p = self.start("fresh", "D-fresh")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        directory, rows = self.ledger("fresh")
        before = self.snapshot(directory)
        out, result = self.advise("fresh")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("REQUESTED", "AWAITING_PREVIOUS", "REVIEW_INTAKE_OR_SEAL"))
        self.assertEqual(result[0]["transfer"], "NO_TRANSFER")
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse(list((self.root / "fresh").glob("lookup-*.txt")))
        # WH14: r1 never returned; a new version without --why keeps AWAIT_PREVIOUS
        # and simulation_research resumes the prior round first.
        p = self.start("fresh2", "D-fresh", text="评估轴承座载荷，做热力仿真对照。工况改为 60 ℃。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.consult("fresh2")["state"], "AWAIT_PREVIOUS")
        self.assertEqual(self.ledger("fresh")[1][0]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(self.ledger("fresh")[1][0]["lookup_used"], "0")
        before = self.snapshot(directory)
        out, result = self.advise("fresh2")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("AWAIT_PREVIOUS", "AWAITING_PREVIOUS", "RESUME_PREVIOUS_FIRST"))
        self.assertEqual(result[0]["transfer"], "NO_TRANSFER")
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse((directory / "r2.tsv").exists())
        self.assertNotIn("NO_NEW_BASIS", (directory / "consult-budget.tsv").read_text())
        # A returned round without --why is BASIS_UNSTATED: state the basis, no search.
        note = self.root / "note.md"
        note.write_text("Consider the support direction.")
        p = self.cli("engineering_workflow.py", "reply", self.root / "fresh", note,
                     "--round", "1", "--author", "reader")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.ledger("fresh")[1][0]["state"], "ANSWERED")
        p = self.start("fresh3", "D-fresh", text="评估轴承座载荷，做热力仿真对照。工况改为 80 ℃。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.consult("fresh3")["state"], "NO_NEW_BASIS_REQUEST")
        before = self.snapshot(directory)
        out, result = self.advise("fresh3")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("NO_NEW_BASIS_REQUEST", "BASIS_UNSTATED", "NEED_BASIS_NO_SEARCH"))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(directory), before)

    def test_no_ticket_or_intake_label_cannot_establish_a_search(self):
        # A legacy NO_MATCH without a lookup ticket has no search provenance.
        p = self.start("searched", "D-searched")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        directory = self.seal("searched", [("NO_MATCH", "local")])
        before = self.snapshot(directory)
        out, result = self.advise("searched")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("REQUESTED", "NO_ORIGINAL", "RECHECK_RECEIPT_NO_SEARCH"))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse(list((self.root / "searched").glob("lookup-*.txt")))
        # Even a directly supplied state must defer to the previous receipt.
        import engineering_workflow as wf
        folder = self.root / "searched"
        intake = folder / "consult.tsv"
        intake.write_text(intake.read_text().replace("\tREQUESTED\t", "\tSEARCHED_NO_NEW\t"))
        (folder / "start.sha256").write_text(wf.manifest(folder))
        out, result = self.advise("searched")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("SEARCHED_NO_NEW", "NO_ORIGINAL", "RECHECK_RECEIPT_NO_SEARCH"))
        self.assertEqual(self.snapshot(directory), before)

    def chain(self):
        with patch.object(sys, "path", [str(Path(__file__).parent), *sys.path]):
            from test_wh14_recovery import Chain
        c = Chain()
        c.setUp()
        self.addCleanup(c.doCleanups)
        return c

    def test_real_search_stops_only_the_bound_gap_and_all_requested_queries(self):
        c = self.chain()
        plan = c.root / sim.PLAN
        plan.write_text(plan.read_text().replace("B\tV1\thot\tk\tW/K", "B\tV1\tcold\tmissing\tN")
                        + "A\tV1\tcold\tother\tN\tdesign\n")
        p = c.real_miss("trial", "D-probe")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        directory, ledger = c.ledger("trial")
        self.assertEqual((ledger[0]["state"], ledger[0]["lookup_used"]), ("SEARCHED_NO_NEW", "1"))
        before = c.snapshot(directory)
        request = c.topics.read_text()
        c.topics.write_text(request + "other\t观察实际报告\n")
        out, rows = c.advise("trial", branch="A")
        self.assertEqual(out.returncode, 2)
        self.assertEqual({r["parameter"]: r["action"] for r in rows},
                         {"missing": "STOP_SEARCHED_NO_NEW", "other": "NEED_RESEARCH_SCOPE"})
        self.assertTrue(all(r["prior_receipt"] == "SEARCHED_NO_NEW" and
                            r["transfer"] == "NO_TRANSFER" for r in rows))
        for branch, topics in (("B", request), ("A", "parameter\tquery\n"),
                               ("A", request.replace("报告", "记录")),
                               ("A", request + "missing\t观察实际记录\n")):
            with self.subTest(branch=branch, topics=topics):
                c.topics.write_text(topics)
                out, rows = c.advise("trial", branch=branch)
                self.assertEqual(out.returncode, 2)
                row = next(r for r in rows if r["parameter"] == "missing")
                self.assertEqual((row["prior_receipt"], row["action"], row["transfer"]),
                                 ("SEARCHED_NO_NEW", "NEED_RESEARCH_SCOPE", "NO_TRANSFER"))
        c.topics.write_text(request)
        out, rows = c.advise("trial", purpose="physical")
        self.assertEqual(out.returncode, 2)
        actions = {r["parameter"]: r["action"] for r in rows}
        self.assertEqual(actions["observed"], "NEED_SAME_CASE_EVIDENCE")
        self.assertEqual(actions["load"], "NEED_SAME_CASE_EVIDENCE")
        self.assertEqual(c.snapshot(directory), before)

    def test_scope_rows_require_the_bound_task_and_its_actual_query_text(self):
        c = self.chain()
        p = c.real_miss("trial", "D-binding")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # Isolate the scope reader. Rebuild only a disposable manifest, never the ticket.
        out = self.root / "research-1"
        out.mkdir()
        (self.root / "r1.tsv").write_text(f"subject\tversion\t{self.root}\n")
        source = c.root / "trial/research-1"
        shutil.copyfile(source / "queries.tsv", out / "queries.tsv")
        original = (source / "gap-queries.tsv").read_text()
        for a, b in (("A__missing", "A__missing"), ("A__missing", "Seat"),
                     ("观察实际报告", "观察实际记录"), ("观察实际报告", "")):
            with self.subTest(replacement=b):
                (out / "gap-queries.tsv").write_text(original.replace(a, b))
                manifest = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n"
                                   for f in sorted(out.glob("*.tsv"))).encode()
                (out / "receipt.sha256").write_bytes(manifest)
                scope = simr._sealed_scope(self.root, 1, hashlib.sha256(manifest).hexdigest())
                self.assertEqual(bool(scope), a == b)

    def test_real_miss_does_not_cover_a_changed_plan(self):
        c = self.chain()
        p = c.real_miss("trial", "D-plan")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        directory = c.ledger("trial")[0]
        before = c.snapshot(directory)
        plan = c.root / sim.PLAN
        original = plan.read_text()
        for name, a, b in (("unit", "missing\tN", "missing\tkN"),
                           ("condition", "cold", "warm"), ("revision", "V1", "V2")):
            with self.subTest(change=name):
                plan.write_text(original.replace(a, b))
                p = c.start(name, "D-plan", text=c.NEUTRAL + "改用另一方案。")
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                out = c.cli("simulation_research.py", c.root / name, "--root", c.evidence,
                            "--revision", "V2" if name == "revision" else "V1", "--branch", "A",
                            "--purpose", "design", "--library", c.library, "--topics", c.topics)
                self.assertEqual(out.returncode, 2)
                rows = csv.DictReader(io.StringIO(out.stdout), delimiter="\t")
                row = next(r for r in rows if r["parameter"] == "missing")
                self.assertEqual((row["prior_receipt"], row["action"]),
                                 ("SEARCHED_NO_NEW", "NEED_RESEARCH_SCOPE"))
                self.assertEqual(c.snapshot(directory), before)

    def test_real_miss_with_unbound_research_keeps_the_prior_receipt(self):
        # Same query text, but the original task never identified this simulation gap.
        c = self.chain()
        d = c.repo / ".git/wf001-consult"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(c.library, d / "library.tsv")
        p = c.neutral("neutral", "D-unbound")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        c.topics.write_text("parameter\tquery\nmissing\t观察实际报告\n")
        directory = c.ledger("neutral")[0]
        before = c.snapshot(directory)
        out, rows = c.advise("neutral")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((rows[0]["prior_receipt"], rows[0]["action"]),
                         ("SEARCHED_NO_NEW", "NEED_RESEARCH_SCOPE"))
        self.assertEqual(c.snapshot(directory), before)

    def test_reservation_reuse_and_quota_do_not_become_searched_no_new(self):
        p = self.start("booking", "D-book")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        directory, rows = self.ledger("booking")
        p = self.cli("engineering_workflow.py", "lookup", self.root / "booking",
                     "neutral sample query", "--round", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("LOOKUP_RESERVED 1/2", p.stdout)
        self.assertEqual(self.ledger("booking")[1][0]["state"], "AWAITING_PREVIOUS")
        before = self.snapshot(directory)
        out, result = self.advise("booking")
        self.assertEqual(out.returncode, 2)
        self.assertEqual(result[0]["prior_receipt"], "AWAITING_PREVIOUS")
        self.assertEqual(result[0]["action"], "REVIEW_INTAKE_OR_SEAL")
        self.assertNotEqual(result[0]["action"], "STOP_SEARCHED_NO_NEW")
        self.assertEqual(self.snapshot(directory), before)
        p = self.cli("engineering_workflow.py", "lookup", self.root / "booking",
                     "neutral sample query", "--round", "1")
        self.assertIn("REUSE_LOOKUP", p.stdout)
        self.assertEqual(self.ledger("booking")[1][0]["state"], "AWAITING_PREVIOUS")
        self.assertEqual(self.ledger("booking")[1][0]["lookup_used"], "1")
        out, result = self.advise("booking")
        self.assertEqual(result[0]["prior_receipt"], "AWAITING_PREVIOUS")
        self.assertNotEqual(result[0]["action"], "STOP_SEARCHED_NO_NEW")
        p = self.cli("engineering_workflow.py", "lookup", self.root / "booking",
                     "another query", "--round", "1")
        self.assertIn("LOOKUP_RESERVED 2/2", p.stdout)
        p = self.cli("engineering_workflow.py", "lookup", self.root / "booking",
                     "third query", "--round", "1")
        self.assertIn("LOOKUP_LIMIT", p.stdout)
        row = self.ledger("booking")[1][0]
        self.assertEqual(row["state"], "QUOTA_EXHAUSTED")
        self.assertEqual(row["lookup_used"], "2")
        self.assertNotIn("NO_NEW_BASIS", row["history"])
        out, result = self.advise("booking")
        self.assertEqual((result[0]["prior_receipt"], result[0]["action"]),
                         ("QUOTA_EXHAUSTED", "STOP_QUOTA_EXHAUSTED"))

    def test_failure_states_keep_distinct_actions(self):
        cases = [("TOOL_UNAVAILABLE", [("BLOCKED", "public")], None, "RECOVER_TOOL_NO_RETRY"),
                 ("NO_ORIGINAL", [("BLOCKED", "local")], None, "RECHECK_RECEIPT_NO_SEARCH"),
                 ("USER_DISABLED", [("USER_DISABLED", "model")], None, "USER_OFF_NO_CONSULT"),
                 ("NO_SAFE_QUERY", [("NO_SAFE_QUERY", "public")], None, "REVIEW_RECEIPT_NO_SEARCH"),
                 ("SUMMARY_DRIFT", [("NO_MATCH", "local")], "b" * 64, "RECHECK_RECEIPT_NO_SEARCH")]
        pending = {"USER_DISABLED", "NO_SAFE_QUERY"}
        for n, (name, rows, tamper, action) in enumerate(cases):
            with self.subTest(state=name):
                decision = f"D-fail-{n}"
                p = self.start(f"fail{n}", decision)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                directory = self.seal(f"fail{n}", rows, tamper=tamper)
                p = self.start(f"fail{n}b", decision,
                               text="评估轴承座载荷，做热力仿真对照。工况改为 70 ℃。")
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertEqual(self.consult(f"fail{n}b")["state"],
                                 "NO_NEW_BASIS_REQUEST" if name in pending else "AWAIT_PREVIOUS")
                ledger = self.ledger(f"fail{n}")[1][0]
                self.assertEqual(ledger["state"], name)
                self.assertEqual(ledger["lookup_used"], "0")
                self.assertNotIn("NO_NEW_BASIS", ledger["history"])
                self.assertFalse((directory / "r2.tsv").exists())
                out, result = self.advise(f"fail{n}b")
                self.assertEqual(out.returncode, 2)
                self.assertEqual((result[0]["prior_receipt"], result[0]["action"]),
                                 (name, action))
                self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
                self.assertFalse(list((self.root / f"fail{n}b").glob("lookup-*.txt")))
        # mode=off and an unconsulted folder never search or call a model
        p = self.start("off", "D-off", text="本次关闭额外咨询。评估轴承座载荷，做热力仿真对照。")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.consult("off")["mode"], "off")
        before = self.snapshot(self.root / "off")
        out, result = self.advise("off")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["prior_receipt"], result[0]["action"]),
                         ("LOCAL_ORIGINALS_ONLY", "USER_OFF_NO_CONSULT"))
        self.assertEqual(self.snapshot(self.root / "off"), before)
        self.assertFalse(list((self.root / "off").glob("lookup-*.txt")))
        # An unconsulted row keeps its own NOT_CONSULTED action.
        import engineering_workflow as wf
        p = self.start("not-consulted", "D-notc")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        folder = self.root / "not-consulted"
        lines = (folder / "consult.tsv").read_text().splitlines()
        fields = lines[1].split("\t")
        fields[1] = "NOT_CONSULTED"
        (folder / "consult.tsv").write_text(lines[0] + "\n" + "\t".join(fields) + "\n")
        (folder / "start.sha256").write_text(wf.manifest(folder))
        out, result = self.advise("not-consulted")
        self.assertEqual(out.returncode, 2)
        self.assertEqual((result[0]["intake"], result[0]["prior_receipt"], result[0]["action"]),
                         ("NOT_CONSULTED", "NOT_CONSULTED", "NOT_CONSULTED"))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)

    def test_physical_gaps_keep_measurement_required_and_never_search(self):
        inputs = self.inputs + (f"A\tV1\tcold\tobserved\tN\tRANGE\t0.1\t0.2\t"
                                f"source.txt\t{self.sha}\t12 to 18 N\tcandidate range\n")
        p = self.start("physical", "D-phys", inputs=inputs)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        before = self.snapshot(self.ledger("physical")[0])
        out, result = self.advise("physical", purpose="physical")
        self.assertEqual(out.returncode, 2)
        self.assertIn("observed=MEASUREMENT_REQUIRED", out.stderr)
        actions = {row["parameter"]: row["action"] for row in result}
        self.assertEqual(actions["observed"], "NEED_SAME_CASE_EVIDENCE")
        self.assertEqual(actions["load"], "NEED_SAME_CASE_EVIDENCE")
        self.assertTrue(all(row["transfer"] == "NO_TRANSFER" for row in result))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(self.ledger("physical")[0]), before)
        self.assertFalse(list((self.root / "physical").glob("lookup-*.txt")))
        # design purpose defers the physical row and only marks the candidate conditional
        out, result = self.advise("physical", purpose="design")
        self.assertEqual(out.returncode, 2)
        self.assertIn("deferred=observed=MEASUREMENT_REQUIRED", out.stderr)
        self.assertIn("conditional=load", out.stderr)
        self.assertEqual({row["parameter"]: row["action"] for row in result},
                         {"missing": "REVIEW_INTAKE_OR_SEAL"})
        self.assertTrue(all(row["transfer"] == "NO_TRANSFER" for row in result))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)

    def test_physical_and_post_solve_gaps_never_search_even_with_local_hit(self):
        plan = ("branch\trevision\tcondition\tparameter\tunit\trequired_for\n"
                "A\tV1\tcold\twater\tK\tdesign\n"
                "A\tV1\tcold\tload\tN\tphysical\n"
                "A\tV1\tcold\tsolid_nodes_Q\tW\tphysical\n")
        inputs = ("branch\trevision\tcondition\tparameter\tunit\tkind\tlower\tupper\t"
                  "source\tsha256\tanchor\trationale\n"
                  f"A\tV1\tcold\twater\tK\tDESIGN\t323.15\t323.15\tsource.txt\t{self.sha}\t"
                  f"12 to 18 N\twater boundary\n"
                  f"A\tV1\tcold\tload\tN\tRANGE\t12\t18\tsource.txt\t{self.sha}\t"
                  f"12 to 18 N\tcandidate range\n")
        p = self.start("physpost", "D-physpost", plan=plan, inputs=inputs)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        match = self.root / "match-phys"
        match.mkdir()
        (match / "passage.txt").write_text("water load bearing load passage\n")
        library = self.root / "match-phys-library.tsv"
        sources.register(library, [(match, "R1", None)])
        topics = self.root / "match-phys-topics.tsv"
        topics.write_text("parameter\tquery\nwater\twater\nload\tbearing load\n")
        directory = self.ledger("physpost")[0]
        before = self.snapshot(directory)
        out = self.cli("simulation_research.py", self.root / "physpost", "--root", self.evidence,
                       "--revision", "V1", "--branch", "A", "--purpose", "physical",
                       "--library", library, "--topics", topics)
        rows = list(csv.DictReader(io.StringIO(out.stdout), delimiter="\t"))
        self.assertEqual(out.returncode, 2)
        self.assertIn("load=MEASUREMENT_REQUIRED", out.stderr)
        self.assertEqual([(row["parameter"], row["action"]) for row in rows],
                         [("load", "NEED_SAME_CASE_EVIDENCE")])
        self.assertTrue(all(row["transfer"] == "NO_TRANSFER" for row in rows))
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse(list((self.root / "physpost").glob("lookup-*.txt")))

    def test_local_search_only_when_round_owned_and_first_sealed(self):
        p = self.start("elig", "D-elig")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # Without a sealed first draft the same pending round is not searched.
        out, result = self.advise("elig")
        self.assertEqual(out.returncode, 2)
        self.assertEqual(result[0]["action"], "REVIEW_INTAKE_OR_SEAL")
        self.assertNotIn("REVIEW_LOCAL_HIT", out.stdout)
        # With the first draft sealed and ownership checked, the read-only
        # diagnostic may search the pinned local library (no lookup ticket).
        match = self.root / "match"
        match.mkdir()
        (match / "passage.txt").write_text("bearing load passage on one line\nsecond line\n")
        library = self.root / "match-library.tsv"
        sources.register(library, [(match, "R1", None)])
        topics = self.root / "match-topics.tsv"
        topics.write_text("parameter\tquery\nmissing\tbearing load passage\n")
        (self.root / "elig/first.pin").write_text("a" * 64 + "\n")
        directory, rows = self.ledger("elig")
        before = self.snapshot(directory)
        argv = ["simulation_research.py", str(self.root / "elig"), "--root", str(self.evidence),
                "--revision", "V1", "--branch", "A", "--purpose", "design",
                "--library", str(library), "--topics", str(topics)]
        import research_actions
        out = io.StringIO()
        with patch.object(simr, "TOOLS", self.tools), \
                patch.object(research_actions, "owner", return_value=None), \
                patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            rc = simr.main()
        self.assertEqual(rc, 2)
        result = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
        self.assertEqual(result[0]["action"], "REVIEW_LOCAL_HIT")
        self.assertEqual(result[0]["local_file"], "passage.txt")
        self.assertEqual(result[0]["lines"], "1-2")
        self.assertEqual(result[0]["transfer"], "NO_TRANSFER")
        self.assertEqual(self.snapshot(directory), before)
        self.assertFalse(list((self.root / "elig").glob("lookup-*.txt")))


if __name__ == "__main__":
    unittest.main()
