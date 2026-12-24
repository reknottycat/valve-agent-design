"""Self-contained regressions for the generic foundation graph and validators."""
import copy
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import foundation_schema
import validate_all
import validate_change
import validate_configuration
import validate_identity
import validate_semantics


def write_evidence(root, rel_path, content, locator="full"):
    path = Path(root) / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return {
        "id": "ev:" + rel_path,
        "kind": "Evidence",
        "config": "",
        "status": "CONFIRMED",
        "evidence": [],
        "depends": [],
        "path": rel_path,
        "sha256": hashlib.sha256(content).hexdigest(),
        "locator": locator,
    }


def base_graph(root, dual=False):
    nodes = []
    register = write_evidence(root, "register.tsv", b"register\n")
    assembly = write_evidence(root, "assembly.sldasm", b"assembly\n")
    p1_model = write_evidence(root, "p1.sldprt", b"p1 model\n")
    p1_native = write_evidence(root, "p1.slddrw", b"p1 drawing\n")
    p1_pdf = write_evidence(root, "p1.pdf", b"p1 pdf\n")
    p1_dims = write_evidence(root, "p1_dims.tsv", b"dims\n")
    tpl_source = write_evidence(root, "tpl_source.slddrw", b"template layout\n")
    tpl_table = write_evidence(root, "templates.tsv", b"template table\n")
    nodes.extend([register, assembly, p1_model, p1_native, p1_pdf, p1_dims, tpl_source, tpl_table])
    p1_sha = p1_model["sha256"]
    nodes.extend(
        [
            {
                "id": "FAN", "kind": "Product", "config": "", "status": "CONFIRMED",
                "evidence": [register["id"]], "depends": [], "name": "Synthetic fan",
                "family": "SYNTHETIC", "specification": "FAN-1",
            },
            {
                "id": "C1", "kind": "Configuration", "config": "C1", "status": "CONFIRMED",
                "evidence": [register["id"]], "depends": [], "product": "FAN", "scope": "assembly",
                "state": "trial", "mass_basis": "UNKNOWN", "total_mass_kg": "",
            },
            {
                "id": "C1:P1", "kind": "PartRevision", "config": "C1", "status": "CONFIRMED",
                "evidence": [p1_model["id"], register["id"]], "depends": [], "part": "P1",
                "revision": "A", "state": "trial", "model": p1_model["id"], "material": "Aluminium",
                "mass_basis": "UNKNOWN", "unit_mass_kg": "", "count_unit": "件",
            },
            {
                "id": "C1:occ:1", "kind": "AssemblyOccurrence", "config": "C1", "status": "CONFIRMED",
                "evidence": [assembly["id"]], "depends": [], "target": "C1:P1", "state": "trial",
                "model_sha256": p1_sha, "assembly": assembly["id"], "occurrence": "P1-1",
                "transform": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
                "quantity": 1,
            },
            {
                "id": "C1:bom:P1", "kind": "BOMRow", "config": "C1", "status": "CONFIRMED",
                "evidence": [register["id"]], "depends": ["C1:occ:1"], "target": "C1:P1",
                "state": "trial", "model_sha256": p1_sha, "qty": 1, "unit": "件",
                "material": "Aluminium", "mass_basis": "UNKNOWN", "unit_mass_kg": "", "total_mass_kg": "",
            },
            {
                "id": "C1:span", "kind": "Parameter", "config": "C1", "status": "CONFIRMED",
                "evidence": [p1_dims["id"]], "depends": [], "target": "C1:P1", "state": "trial",
                "feature": "span", "quantity": "length", "unit": "mm", "datum": "center",
                "value": "80.000", "aliases": ["span"],
            },
            {
                "id": "C1:view:1", "kind": "DrawingLink", "config": "C1", "status": "CONFIRMED",
                "evidence": [p1_native["id"], p1_pdf["id"], p1_dims["id"]], "depends": ["C1:span"],
                "target": "C1:P1", "state": "trial", "model_sha256": p1_sha, "drawing": "D-P1",
                "revision": "A", "native": p1_native["id"], "pdf": p1_pdf["id"], "view": "front",
                "references": [],
                "uses": [{"parameter": "C1:span", "state": "trial", "unit": "mm", "datum": "center", "value": "80.000"}],
            },
            {
                "id": "C1:rule:1", "kind": "Rule", "config": "C1", "status": "ASSUMED",
                "evidence": [register["id"]], "depends": ["C1:span"], "rule_kind": "FORMULA",
                "statement": "Synthetic relation", "expression": "y = 1", "scope": "Synthetic test",
                "authority": "STUDY_ASSUMPTION", "confidence": 80,
                "confidence_basis": "Synthetic fixture only",
            },
            {
                "id": "template:P1", "kind": "DrawingTemplate", "config": "", "status": "ASSUMED",
                "evidence": [tpl_table["id"], tpl_source["id"]], "depends": [], "product": "FAN",
                "part_family": "P1", "layout_sample": "tpl_source.slddrw",
                "sample_sha256": tpl_source["sha256"], "layout_asset": tpl_source["id"],
                "view_slots": ["front"], "current_drawing": "D-P1", "title_bar": "T",
                "tech_header": "H", "dimension_count": 1, "state": "trial",
                "source_model_sha256": p1_sha, "usage": "layout only", "confidence": 75,
                "confidence_basis": "Synthetic layout fixture",
            },
        ]
    )
    if dual:
        p2_model = write_evidence(root, "p2.sldprt", b"p2 model\n")
        p2_native = write_evidence(root, "p2.slddrw", b"p2 drawing\n")
        p2_pdf = write_evidence(root, "p2.pdf", b"p2 pdf\n")
        nodes.extend([p2_model, p2_native, p2_pdf])
        p2_sha = p2_model["sha256"]
        nodes.extend(
            [
                {
                    "id": "C2", "kind": "Configuration", "config": "C2", "status": "CONFIRMED",
                    "evidence": [register["id"]], "depends": [], "product": "FAN", "scope": "standalone",
                    "state": "trial", "mass_basis": "UNKNOWN", "total_mass_kg": "",
                },
                {
                    "id": "C2:P2", "kind": "PartRevision", "config": "C2", "status": "CONFIRMED",
                    "evidence": [p2_model["id"], register["id"]], "depends": [], "part": "P2",
                    "revision": "B", "state": "trial", "model": p2_model["id"], "material": "UNKNOWN",
                    "mass_basis": "UNKNOWN", "unit_mass_kg": "", "count_unit": "件",
                },
                {
                    "id": "C2:span", "kind": "Parameter", "config": "C2", "status": "CONFIRMED",
                    "evidence": [p2_native["id"]], "depends": [], "target": "C2:P2", "state": "trial",
                    "feature": "span", "quantity": "length", "unit": "mm", "datum": "center",
                    "value": "80.200", "aliases": ["span"],
                },
                {
                    "id": "C2:view:1", "kind": "DrawingLink", "config": "C2", "status": "CONFIRMED",
                    "evidence": [p2_native["id"], p2_pdf["id"]], "depends": ["C2:span"],
                    "target": "C2:P2", "state": "trial", "model_sha256": p2_sha, "drawing": "D-P2",
                    "revision": "B", "native": p2_native["id"], "pdf": p2_pdf["id"], "view": "front",
                    "references": [],
                    "uses": [{"parameter": "C2:span", "state": "trial", "unit": "mm", "datum": "center", "value": "80.200"}],
                },
            ]
        )
    return {
        "schema": "rd-foundation/0.1",
        "revision": "SYNTH-1",
        "usage": "TEST_ONLY",
        "transfer": "NO_TRANSFER",
        "nodes": nodes,
    }


def node_by_id(graph, node_id):
    return next(node for node in graph["nodes"] if node["id"] == node_id)


class FoundationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.graph = base_graph(self.root)

    def test_valid_synthetic_graph_passes(self):
        errors, warnings = validate_all.run(self.graph, self.root)
        self.assertEqual(errors, [])
        self.assertTrue(any("MASS_UNKNOWN" in item for item in warnings))

    def test_dual_spec_change_isolated(self):
        graph = base_graph(self.root, dual=True)
        errors, _ = validate_all.run(graph, self.root)
        self.assertEqual(errors, [])
        changed = validate_change.apply_param_changes(graph, ["C2:span=80.300"])
        paths = validate_change.impact(graph["nodes"], changed["nodes"])
        self.assertEqual(set(paths), {"C2", "C2:P2", "C2:span", "C2:view:1"})
        self.assertFalse(any(key.startswith("C1") for key in paths))

    def test_negative_evidence_sha(self):
        graph = copy.deepcopy(self.graph)
        ev = next(node for node in graph["nodes"] if node["kind"] == "Evidence")
        ev["sha256"] = "0" * 64
        errors, _ = validate_identity.check(graph, self.root)
        self.assertTrue(any(item.startswith("EVIDENCE_SHA256") for item in errors))

    def test_negative_bom_quantity(self):
        graph = copy.deepcopy(self.graph)
        node_by_id(graph, "C1:bom:P1")["qty"] = 2
        errors, _ = validate_configuration.check(graph)
        self.assertTrue(any(item.startswith("BOM_QUANTITY_MISMATCH") for item in errors))

    def test_negative_bom_mass_mismatch(self):
        graph = copy.deepcopy(self.graph)
        node_by_id(graph, "C1:P1")["unit_mass_kg"] = "0.100"
        node_by_id(graph, "C1:bom:P1")["unit_mass_kg"] = "0.100"
        node_by_id(graph, "C1:bom:P1")["total_mass_kg"] = "0.200"
        errors, _ = validate_configuration.check(graph)
        self.assertTrue(any(item.startswith("BOM_LINE_MASS_MISMATCH") for item in errors))

    def test_negative_hold_used_as_confirmed(self):
        graph = copy.deepcopy(self.graph)
        node_by_id(graph, "C1:span")["status"] = "HOLD"
        errors, _ = validate_semantics.check(graph)
        self.assertTrue(any(item.startswith("HOLD_VALUE_USED_AS_CONFIRMED") for item in errors))

    def test_negative_duplicate_parameter(self):
        graph = copy.deepcopy(self.graph)
        duplicate = copy.deepcopy(node_by_id(graph, "C1:span"))
        duplicate["id"] = "C1:span2"
        duplicate["aliases"] = []
        graph["nodes"].append(duplicate)
        errors, _ = validate_semantics.check(graph)
        self.assertTrue(any(item.startswith("PARAMETER_DUPLICATE") for item in errors))

    def test_negative_duplicate_id(self):
        graph = copy.deepcopy(self.graph)
        graph["nodes"].append(copy.deepcopy(graph["nodes"][0]))
        errors = foundation_schema.validate_structure(graph)
        self.assertTrue(any(item.startswith("DUPLICATE_ID") for item in errors))

    def test_negative_unknown_field(self):
        graph = copy.deepcopy(self.graph)
        graph["nodes"][-1]["unexpected"] = True
        errors = foundation_schema.validate_structure(graph)
        self.assertTrue(any("unknown fields" in item for item in errors))

    def test_negative_template_sample_sha(self):
        graph = copy.deepcopy(self.graph)
        node_by_id(graph, "template:P1")["sample_sha256"] = "0" * 64
        errors, _ = validate_identity.check(graph, self.root)
        self.assertTrue(any(item.startswith("TEMPLATE_SAMPLE_SHA_MISMATCH") for item in errors))

    def test_same_name_different_sha_in_one_config(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a").mkdir()
            (root / "b").mkdir()
            (root / "a" / "part.SLDPRT").write_bytes(b"one")
            (root / "b" / "part.SLDPRT").write_bytes(b"two")
            sha_a = hashlib.sha256(b"one").hexdigest()
            sha_b = hashlib.sha256(b"two").hexdigest()
            graph = {
                "schema": "rd-foundation/0.1", "revision": "SYNTH", "usage": "TEST_ONLY",
                "transfer": "NO_TRANSFER",
                "nodes": [
                    {"id": "ev:a", "kind": "Evidence", "config": "", "status": "CONFIRMED",
                     "evidence": [], "depends": [], "path": "a/part.SLDPRT", "sha256": sha_a, "locator": "full"},
                    {"id": "ev:b", "kind": "Evidence", "config": "", "status": "CONFIRMED",
                     "evidence": [], "depends": [], "path": "b/part.SLDPRT", "sha256": sha_b, "locator": "full"},
                    {"id": "P", "kind": "Product", "config": "", "status": "CONFIRMED",
                     "evidence": ["ev:a"], "depends": [], "name": "synthetic"},
                    {"id": "C", "kind": "Configuration", "config": "C", "status": "CONFIRMED",
                     "evidence": ["ev:a"], "depends": [], "product": "P", "scope": "assembly",
                     "state": "trial", "mass_basis": "UNKNOWN", "total_mass_kg": ""},
                    {"id": "C:p1", "kind": "PartRevision", "config": "C", "status": "CONFIRMED",
                     "evidence": ["ev:a"], "depends": [], "part": "P", "revision": "A",
                     "state": "trial", "model": "ev:a", "material": "UNKNOWN",
                     "mass_basis": "UNKNOWN", "unit_mass_kg": "", "count_unit": "件"},
                    {"id": "C:p2", "kind": "PartRevision", "config": "C", "status": "CONFIRMED",
                     "evidence": ["ev:b"], "depends": [], "part": "P", "revision": "B",
                     "state": "trial", "model": "ev:b", "material": "UNKNOWN",
                     "mass_basis": "UNKNOWN", "unit_mass_kg": "", "count_unit": "件"},
                ],
            }
            errors, _ = validate_identity.check(graph, root)
            self.assertTrue(any(item.startswith("SAME_NAME_DIFF_SHA") for item in errors))


if __name__ == "__main__":
    unittest.main()
