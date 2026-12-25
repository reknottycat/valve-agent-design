"""Offline BOM view regressions. Views are internal checks, not engineering approval."""
from copy import deepcopy
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import bom_view


IDENTITY = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def synthetic():
    """Small assembly with a piece part A (2) and a pair part B (6 pairs)."""
    nodes = []

    def add(**node):
        nodes.append(node)
        return node

    evidence = {}
    for name in ("asm.sldasm", "register.tsv", "a.sldprt", "b.sldprt"):
        key = "ev:" + name
        evidence[name] = key
        add(id=key, kind="Evidence", config="", status="CONFIRMED", evidence=[], depends=[],
            path=name, sha256=digest(name), locator="synthetic fixture")
    add(id="P", kind="Product", config="", status="CONFIRMED",
        evidence=[evidence["register.tsv"]], depends=[], name="Synthetic assembly")
    add(id="C", kind="Configuration", config="C", status="CONFIRMED",
        evidence=[evidence["register.tsv"]], depends=[], product="P", scope="assembly",
        state="installed", mass_basis="dry", total_mass_kg="")
    for key, unit, material, mass in (("A", "件", "Steel", "1.25"), ("B", "对", "Rubber", "0.10")):
        add(id=key, kind="PartRevision", config="C", status="CONFIRMED",
            evidence=[evidence["register.tsv"]], depends=[], part=key, revision="R1",
            state="installed", model=evidence[key.lower() + ".sldprt"], material=material,
            count_unit=unit, mass_basis="dry", unit_mass_kg=mass)
    for position in (1, 2):
        add(id=f"inst:A-{position}", kind="AssemblyOccurrence", config="C", status="CONFIRMED",
            evidence=[evidence["asm.sldasm"]], depends=[], target="A", state="installed",
            model_sha256=digest("a.sldprt"), assembly=evidence["asm.sldasm"],
            occurrence=f"A-{position}", transform=IDENTITY, quantity=1)
    for position in range(1, 7):
        add(id=f"inst:B-{position}", kind="AssemblyOccurrence", config="C", status="CONFIRMED",
            evidence=[evidence["asm.sldasm"]], depends=[], target="B", state="installed",
            model_sha256=digest("b.sldprt"), assembly=evidence["asm.sldasm"],
            occurrence=f"B-{position}", transform=IDENTITY, quantity=1)
    add(id="bom:A", kind="BOMRow", config="C", status="CONFIRMED",
        evidence=[evidence["register.tsv"]], depends=[], target="A", state="installed",
        model_sha256=digest("a.sldprt"), qty=2, unit="件", material="Steel", mass_basis="dry",
        unit_mass_kg="1.25", total_mass_kg="2.50")
    add(id="bom:B", kind="BOMRow", config="C", status="CONFIRMED",
        evidence=[evidence["register.tsv"]], depends=[], target="B", state="installed",
        model_sha256=digest("b.sldprt"), qty=6, unit="对", material="Rubber", mass_basis="dry",
        unit_mass_kg="0.10", total_mass_kg="0.60")
    return {"version": 1, "revision": "SYN-BOM-1", "nodes": nodes}


def find(graph, node_id):
    return next(node for node in graph["nodes"] if node["id"] == node_id)


def changed(graph, node_id, **fields):
    result = deepcopy(graph)
    find(result, node_id).update(fields)
    return result


def without(graph, *node_ids):
    result = deepcopy(graph)
    result["nodes"] = [node for node in result["nodes"] if node["id"] not in node_ids]
    return result


def codes(report):
    return {issue["code"] for issue in report["issues"]}


def row_for(report, part, config="C"):
    return next(row for row in report["rows"] if row["config"] == config and row["part"] == part)


REPOSITORY = next(
    (path for path in Path(__file__).resolve().parents
     if (path / "outputs/r05q-config-20261223/当前/configuration-graph.json").is_file()),
    None,
)
GRAPH = (REPOSITORY / "outputs/r05q-config-20261223/当前/configuration-graph.json"
         if REPOSITORY else None)
DELIVERED = REPOSITORY / "outputs/bom-view-20261223" if REPOSITORY else None


class SyntheticBomViewTests(unittest.TestCase):
    def setUp(self):
        self.graph = synthetic()

    def test_positive_fixture_closes(self):
        bom_view.config_schema.validate(self.graph)
        report = bom_view.evaluate(self.graph)
        self.assertTrue(report["closed"])
        self.assertEqual(report["summary"]["blocking_issues"], 0)
        self.assertEqual(report["issues"], [])
        self.assertEqual((report["summary"]["rows"], report["summary"]["instances"]), (2, 8))
        self.assertEqual((row_for(report, "A")["qty"], row_for(report, "A")["unit"]), (2, "件"))
        self.assertEqual((row_for(report, "B")["qty"], row_for(report, "B")["unit"]), (6, "对"))
        self.assertEqual({row["status"] for row in report["rows"]}, {"CONFIRMED"})
        self.assertTrue(next(c for c in report["configurations"] if c["config"] == "C")["closed"])

    def test_v1_occurrence_quantity_is_one_and_derivation_sums_it(self):
        graph = changed(self.graph, "inst:B-1", quantity=2)
        with self.assertRaises(ValueError):
            bom_view.config_schema.validate(graph)
        report = bom_view.evaluate(graph)
        self.assertIn("OCCURRENCE_QUANTITY", codes(report))
        self.assertEqual(row_for(report, "B")["qty"], 7)
        self.assertFalse(report["closed"])

    def test_quantity_mismatch_blocks(self):
        report = bom_view.evaluate(changed(self.graph, "bom:B", qty=5))
        self.assertIn("BOM_QTY_MISMATCH", codes(report))
        self.assertFalse(report["closed"])
        row = row_for(report, "B")
        self.assertEqual(row["qty"], 6)
        self.assertEqual(row["status"], "BLOCKED")

    def test_line_mass_must_equal_unit_mass_times_quantity(self):
        report = bom_view.evaluate(changed(self.graph, "bom:B", total_mass_kg="0.59"))
        self.assertIn("BOM_LINE_MASS_MISMATCH", codes(report))
        self.assertFalse(report["closed"])
        self.assertEqual(row_for(report, "B")["status"], "BLOCKED")
        self.assertEqual(row_for(report, "B")["total_mass_kg"], "0.59")
        self.assertTrue(bom_view.evaluate(changed(self.graph, "bom:B", total_mass_kg="0.6000009"))["closed"])
        self.assertFalse(bom_view.evaluate(changed(self.graph, "bom:B", total_mass_kg="0.600002"))["closed"])

    def test_mass_present_without_basis_blocks(self):
        graph = changed(self.graph, "B", mass_basis="UNKNOWN")
        graph = changed(graph, "bom:B", mass_basis="UNKNOWN")
        report = bom_view.evaluate(graph)
        self.assertIn("MASS_BASIS_MISSING", codes(report))
        self.assertFalse(report["closed"])
        self.assertEqual(row_for(report, "B")["status"], "BLOCKED")

    def test_unknown_material_and_mass_stay_hold_and_are_not_zero(self):
        graph = changed(self.graph, "B", material="UNKNOWN", mass_basis="UNKNOWN",
                        unit_mass_kg="")
        graph = changed(graph, "bom:B", material="UNKNOWN", mass_basis="UNKNOWN",
                        unit_mass_kg="", total_mass_kg="")
        report = bom_view.evaluate(graph)
        self.assertTrue(report["closed"])
        row = row_for(report, "B")
        self.assertEqual(row["status"], "HOLD")
        self.assertEqual(row["material"], "UNKNOWN")
        self.assertEqual(row["mass_basis"], "UNKNOWN")
        self.assertEqual(row["unit_mass_kg"], "")
        self.assertEqual(row["total_mass_kg"], "")
        for code in ("MATERIAL_UNKNOWN", "MASS_UNKNOWN", "MASS_BASIS_UNKNOWN"):
            self.assertIn(code, row["issues"])
        self.assertEqual(report["summary"]["row_status"]["CONFIRMED"], 1)
        self.assertEqual(report["summary"]["row_status"]["HOLD"], 1)
        self.assertEqual(row_for(report, "A")["status"], "CONFIRMED")

    def test_unusable_source_status_holds_instead_of_confirming(self):
        report = bom_view.evaluate(changed(self.graph, "B", status="UNKNOWN"))
        self.assertIn("SOURCE_STATUS_UNKNOWN", codes(report))
        self.assertEqual(row_for(report, "B")["status"], "HOLD")
        self.assertTrue(report["closed"])

    def test_configuration_total_cannot_hide_unknown_rows(self):
        unknown = changed(self.graph, "B", material="UNKNOWN", mass_basis="UNKNOWN",
                          unit_mass_kg="")
        unknown = changed(unknown, "bom:B", material="UNKNOWN", mass_basis="UNKNOWN",
                          unit_mass_kg="", total_mass_kg="")
        blocked = bom_view.evaluate(changed(unknown, "C", total_mass_kg="3.10"))
        self.assertIn("CONFIG_TOTAL_MASS_UNPROVEN", codes(blocked))
        self.assertFalse(blocked["closed"])
        self.assertTrue(bom_view.evaluate(changed(self.graph, "C", total_mass_kg="3.10"))["closed"])
        mismatch = bom_view.evaluate(changed(self.graph, "C", total_mass_kg="3.11"))
        self.assertIn("CONFIG_MASS_MISMATCH", codes(mismatch))
        self.assertFalse(mismatch["closed"])

    def test_six_pairs_are_not_six_pieces_or_twelve_pieces(self):
        as_pieces = bom_view.evaluate(changed(self.graph, "bom:B", unit="片"))
        self.assertIn("BOM_UNIT_MISMATCH", codes(as_pieces))
        self.assertFalse(as_pieces["closed"])
        row = row_for(as_pieces, "B")
        self.assertEqual((row["qty"], row["unit"]), (6, "对"))
        self.assertEqual(row["status"], "BLOCKED")

        doubled = bom_view.evaluate(changed(self.graph, "bom:B", qty=12, unit="件"))
        self.assertTrue({"BOM_QTY_MISMATCH", "BOM_UNIT_MISMATCH"} <= codes(doubled))
        self.assertFalse(doubled["closed"])
        row = row_for(doubled, "B")
        self.assertEqual((row["qty"], row["unit"]), (6, "对"))

    def test_missing_and_orphan_bom_rows_block(self):
        missing = bom_view.evaluate(without(self.graph, "bom:B"))
        self.assertIn("BOM_ROW_MISSING", codes(missing))
        self.assertFalse(missing["closed"])
        row = row_for(missing, "B")
        self.assertEqual((row["qty"], row["unit"]), (6, "对"))
        self.assertEqual(row["status"], "BLOCKED")

        orphan = bom_view.evaluate(without(self.graph, *[f"inst:B-{i}" for i in range(1, 7)]))
        self.assertIn("BOM_ROW_WITHOUT_OCCURRENCE", codes(orphan))
        self.assertFalse(orphan["closed"])
        row = row_for(orphan, "B")
        self.assertEqual(row["qty"], 0)
        self.assertEqual(row["status"], "BLOCKED")

    def test_duplicate_bom_row_blocks(self):
        graph = deepcopy(self.graph)
        graph["nodes"].append(dict(find(graph, "bom:B"), id="bom:B2"))
        report = bom_view.evaluate(graph)
        self.assertIn("BOM_ROW_DUPLICATE", codes(report))
        self.assertFalse(report["closed"])

    def test_material_and_model_conflicts_block(self):
        material = bom_view.evaluate(changed(self.graph, "bom:A", material="Alu"))
        self.assertIn("BOM_MATERIAL_MISMATCH", codes(material))
        self.assertFalse(material["closed"])
        model = bom_view.evaluate(changed(self.graph, "A", model="ev:b.sldprt"))
        self.assertTrue({"OCCURRENCE_MODEL_MISMATCH", "BOM_MODEL_MISMATCH"} <= codes(model))
        self.assertFalse(model["closed"])

    def test_standalone_configuration_is_not_an_assembly_row(self):
        graph = deepcopy(self.graph)
        graph["nodes"].append(dict(
            id="S", kind="Configuration", config="S", status="CONFIRMED",
            evidence=["ev:register.tsv"], depends=[], product="P", scope="standalone",
            state="free", mass_basis="dry", total_mass_kg=""))
        graph["nodes"].append(dict(
            id="F", kind="PartRevision", config="S", status="CONFIRMED",
            evidence=["ev:register.tsv"], depends=[], part="F", revision="R1", state="free",
            model="ev:b.sldprt", material="Steel", count_unit="件", mass_basis="dry",
            unit_mass_kg="0.10"))
        report = bom_view.evaluate(graph)
        self.assertTrue(report["closed"])
        self.assertFalse(any(row["config"] == "S" for row in report["rows"]))
        summary = next(item for item in report["configurations"] if item["config"] == "S")
        self.assertEqual((summary["rows"], summary["instances"]), (0, 0))
        self.assertEqual([part["part"] for part in summary["standalone_parts"]], ["F"])
        self.assertIn("COVERED_STANDALONE", {item["status"] for item in report["coverage"]})

    def test_cli_writes_views_and_uses_exit_code(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            graph_path = work / "graph.json"
            graph_path.write_text(json.dumps(self.graph, ensure_ascii=False), encoding="utf-8")
            out = work / "out"
            run = subprocess.run(
                [sys.executable, "-B", str(TOOLS / "bom_view.py"), str(graph_path), str(out)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("NO_TRANSFER", run.stdout)
            with (out / "bom-view.tsv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            self.assertEqual(tuple(rows[0].keys()), bom_view.FIELDS)
            self.assertEqual(len(rows), 2)
            report = json.loads((out / "bom-view.json").read_text(encoding="utf-8"))
            self.assertTrue(report["closed"])
            self.assertEqual(len(report["rows"]), 2)
            self.assertEqual(report["transfer"], "NO_TRANSFER")

            bad = changed(self.graph, "bom:B", qty=5)
            bad_path = work / "bad.json"
            bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            bad_out = work / "bad-out"
            blocked = subprocess.run(
                [sys.executable, "-B", str(TOOLS / "bom_view.py"), str(bad_path), str(bad_out)],
                capture_output=True, text=True, timeout=30)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("BOM_QTY_MISMATCH", blocked.stdout)
            blocked_report = json.loads((bad_out / "bom-view.json").read_text(encoding="utf-8"))
            self.assertFalse(blocked_report["closed"])
            with (bad_out / "issues.tsv").open(encoding="utf-8", newline="") as stream:
                issues = list(csv.DictReader(stream, delimiter="\t"))
            self.assertIn(("BOM_QTY_MISMATCH", "BLOCK"),
                          {(item["code"], item["severity"]) for item in issues})


@unittest.skipUnless(GRAPH and GRAPH.is_file(), "real configuration graph not present")
class RealConfigurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = bom_view.load_graph(GRAPH)
        cls.report = bom_view.evaluate(cls.graph)

    def test_j_configuration_closes_with_five_rows_and_fifteen_instances(self):
        rows = [row for row in self.report["rows"] if row["config"] == "J"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(
            {row["part"]: (row["qty"], row["unit"]) for row in rows},
            {"B01": (1, "件"), "S02": (1, "件"), "P10": (1, "件"),
             "F07": (6, "件"), "WP": (6, "对")})
        self.assertEqual(sum(row["qty"] for row in rows), 15)
        self.assertEqual(sum(row["occurrence_count"] for row in rows), 15)
        j = next(item for item in self.report["configurations"] if item["config"] == "J")
        self.assertEqual((j["rows"], j["instances"], j["occurrence_count"]), (5, 15, 15))
        self.assertTrue(j["closed"])
        self.assertTrue(self.report["closed"])
        self.assertEqual(self.report["summary"]["blocking_issues"], 0)

    def test_unknown_values_are_retained_and_never_confirmed(self):
        rows = [row for row in self.report["rows"] if row["config"] == "J"]
        for row in rows:
            self.assertEqual(row["material"], "UNKNOWN")
            self.assertEqual(row["mass_basis"], "UNKNOWN")
            self.assertEqual(row["unit_mass_kg"], "")
            self.assertEqual(row["total_mass_kg"], "")
            self.assertEqual(row["status"], "HOLD")
            for code in ("MATERIAL_UNKNOWN", "MASS_UNKNOWN", "MASS_BASIS_UNKNOWN"):
                self.assertIn(code, row["issues"])
        self.assertEqual(self.report["summary"]["row_status"]["CONFIRMED"], 0)
        self.assertEqual(self.report["summary"]["row_status"]["HOLD"], 5)

    def test_scopes_stay_separate_and_whole_machine_stays_coverage_unknown(self):
        self.assertNotIn("S03", {row["part"] for row in self.report["rows"]})
        b60 = next(item for item in self.report["configurations"] if item["config"] == "B60")
        self.assertEqual(b60["scope"], "standalone")
        self.assertEqual((b60["rows"], b60["instances"]), (0, 0))
        self.assertEqual([part["part"] for part in b60["standalone_parts"]], ["S03"])
        self.assertEqual(b60["standalone_parts"][0]["status"], "HOLD")
        coverage = {item["scope"]: item for item in self.report["coverage"]}
        self.assertEqual(coverage["J"]["status"], "COVERED")
        self.assertEqual(coverage["B60"]["status"], "COVERED_STANDALONE")
        unknown = [item for item in self.report["coverage"] if item["status"] == "COVERAGE_UNKNOWN"]
        self.assertTrue(any("22" in item["scope"] and "83" in item["scope"] for item in unknown))
        self.assertEqual(self.report["summary"]["coverage_unknown"], 1)
        j = next(item for item in self.report["configurations"] if item["config"] == "J")
        self.assertEqual(j["total_mass_kg"], "")

    def test_real_cli_exits_zero_and_writes_five_j_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "view"
            run = subprocess.run(
                [sys.executable, "-B", str(TOOLS / "bom_view.py"), str(GRAPH), str(out)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("NO_TRANSFER", run.stdout)
            with (out / "bom-view.tsv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream, delimiter="\t"))
            self.assertEqual(len(rows), 5)
            self.assertEqual({row["config"] for row in rows}, {"J"})
            report = json.loads((out / "bom-view.json").read_text(encoding="utf-8"))
            self.assertTrue(report["closed"])
            self.assertEqual(report["summary"]["instances"], 15)
            self.assertEqual(report["summary"]["row_status"]["CONFIRMED"], 0)

    @unittest.skipUnless(DELIVERED and (DELIVERED / "bom-view.tsv").is_file(),
                         "delivered BOM view not generated")
    def test_delivered_view_matches_current_graph(self):
        with (DELIVERED / "bom-view.tsv").open(encoding="utf-8", newline="") as stream:
            delivered = list(csv.DictReader(stream, delimiter="\t"))
        columns = ("row_id", "config", "part", "state", "qty", "unit", "status",
                   "material", "mass_basis", "unit_mass_kg", "total_mass_kg", "issues")
        expected = [{**row, "qty": str(row["qty"]), "issues": ";".join(row["issues"])}
                    for row in self.report["rows"]]
        self.assertEqual([{key: row[key] for key in columns} for row in delivered],
                         [{key: row[key] for key in columns} for row in expected])
        self.assertIn("NO_TRANSFER", (DELIVERED / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
