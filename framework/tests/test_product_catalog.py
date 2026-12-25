"""Offline product-catalog tests. Real DN200 seed plus synthetic mutations."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

FRAMEWORK = Path(__file__).resolve().parents[1]
ROOT = FRAMEWORK.parents[3]
SEED = FRAMEWORK.parents[2] / "product-catalog-20261223" / "catalog.json"
CONFIG_GRAPH = ROOT / "outputs" / "r05q-config-20261223" / "当前" / "configuration-graph.json"
TOOLS = FRAMEWORK / "tools"
sys.path.insert(0, str(TOOLS))
import product_catalog


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", str(TOOLS / "product_catalog.py"), *map(str, args)],
        cwd=FRAMEWORK,
        capture_output=True,
        text=True,
        timeout=30,
    )


@unittest.skipUnless(SEED.is_file() and CONFIG_GRAPH.is_file(), "private DN200 product catalog seed and configuration graph are not distributed in the public repository")
class ProductCatalogSeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = product_catalog.load(SEED)

    def setUp(self):
        self.catalog = deepcopy(self.seed)

    def spec(self, catalog=None):
        return (self.catalog if catalog is None else catalog)["specs"][0]

    def rejected(self, catalog=None, code=None, path_prefix=None):
        issues = product_catalog.validate(
            self.catalog if catalog is None else catalog, root=ROOT
        )
        self.assertTrue(issues, "invalid catalog accepted")
        for issue in issues:
            self.assertEqual(len(issue), 3, issue)
            self.assertTrue(all(isinstance(part, str) and part for part in issue), issue)
            self.assertTrue(issue[1].startswith("$"), issue)
        if code is not None:
            self.assertIn(code, {item[0] for item in issues}, issues)
        if path_prefix is not None:
            self.assertTrue(
                any(item[1].startswith(path_prefix) for item in issues),
                f"no issue at {path_prefix}: {issues}",
            )
        return issues

    def test_dn200_seed_validates_with_real_evidence(self):
        catalog = product_catalog.load(SEED)
        self.assertEqual(product_catalog.validate(catalog, root=ROOT), [])
        self.assertEqual(catalog["schema"], "product-catalog/1")
        family = product_catalog.find_family(catalog, "FAM-MARINE-CHECK-CUTOFF")
        series = product_catalog.find_series(catalog, "SER-522-35.4179")
        spec = product_catalog.find_spec(catalog, "DN200")
        self.assertIsNotNone(family)
        self.assertIsNotNone(series)
        self.assertIsNotNone(spec)
        self.assertEqual(series["family_id"], family["id"])
        self.assertEqual(spec["series_id"], series["id"])
        self.assertEqual(family["name"]["value"], "船用止回截止阀")
        self.assertEqual(family["name"]["status"], "CONFIRMED")
        self.assertIsNone(series["name"]["value"])
        self.assertEqual(series["name"]["status"], "UNKNOWN")
        self.assertEqual(spec["id"], "DN200")
        self.assertEqual(spec["configuration_product_id"], "DN200")
        self.assertEqual(spec["status"], "HOLD")
        fields = spec["fields"]
        self.assertEqual(fields["designation"]["value"], "522-35.4179СБ")
        self.assertEqual(fields["designation"]["status"], "CONFIRMED")
        self.assertEqual(fields["nominal_diameter"]["value"], "DN200")
        self.assertEqual(fields["nominal_diameter"]["status"], "CONFIRMED")
        for name, status in (
            ("nominal_pressure", "HOLD"),
            ("design_pressure", "HOLD"),
            ("temperature_range", "UNKNOWN"),
            ("material", "HOLD"),
        ):
            self.assertIsNone(fields[name]["value"], name)
            self.assertIsNone(fields[name]["unit"], name)
            self.assertEqual(fields[name]["status"], status, name)
        self.assertEqual(spec["standard_refs"], ["STD-GOST-1536-76"])
        self.assertEqual(catalog["standards"][0]["status"], "HOLD")
        self.assertEqual(catalog["transfer"], "NO_TRANSFER")

    def test_seed_aligns_with_configuration_graph_product(self):
        graph = json.loads(CONFIG_GRAPH.read_text(encoding="utf-8"))
        product_ids = {
            node["id"] for node in graph["nodes"] if node.get("kind") == "Product"
        }
        spec = product_catalog.find_spec(self.catalog, "DN200")
        self.assertIn("DN200", product_ids)
        self.assertIn(spec["id"], product_ids)
        self.assertIn(spec["configuration_product_id"], product_ids)
        self.assertTrue(
            any(
                node.get("kind") == "Configuration"
                and node.get("product") == spec["configuration_product_id"]
                for node in graph["nodes"]
            )
        )

    def test_queries_return_records_or_none(self):
        self.assertEqual(
            product_catalog.find_family(self.catalog, "FAM-MARINE-CHECK-CUTOFF")["kind"],
            "ProductFamily",
        )
        self.assertEqual(
            product_catalog.find_series(self.catalog, "SER-522-35.4179")["kind"],
            "ProductSeries",
        )
        self.assertEqual(product_catalog.find_spec(self.catalog, "DN200")["kind"], "ProductSpec")
        self.assertEqual(product_catalog.query(self.catalog, "DN200", "spec")["id"], "DN200")
        self.assertEqual(product_catalog.query(self.catalog, "DN200")["kind"], "ProductSpec")
        self.assertIsNone(product_catalog.find_spec(self.catalog, "DN999"))
        self.assertIsNone(product_catalog.query(self.catalog, "DN999"))

    def test_cli_accepts_seed_and_queries_spec(self):
        validate_run = run_cli("../../../product-catalog-20261223/catalog.json")
        self.assertEqual(validate_run.returncode, 0, validate_run.stdout + validate_run.stderr)
        self.assertIn("PRODUCT_CATALOG_VALID", validate_run.stdout)
        self.assertIn("PC-DN200-R01", validate_run.stdout)
        self.assertIn("NO_TRANSFER", validate_run.stdout)
        query_run = run_cli(
            "../../../product-catalog-20261223/catalog.json", "--kind", "spec", "--id", "DN200"
        )
        self.assertEqual(query_run.returncode, 0, query_run.stdout + query_run.stderr)
        self.assertEqual(json.loads(query_run.stdout)["id"], "DN200")
        missing_run = run_cli(
            "../../../product-catalog-20261223/catalog.json", "--kind", "spec", "--id", "DN999"
        )
        self.assertNotEqual(missing_run.returncode, 0)
        self.assertIn("NOT_FOUND", missing_run.stderr)

    def test_validator_does_not_mutate_input(self):
        before = deepcopy(self.catalog)
        self.assertEqual(product_catalog.validate(self.catalog, root=ROOT), [])
        self.assertEqual(self.catalog, before)

    def test_duplicate_spec_id_rejected(self):
        self.catalog["specs"].append(deepcopy(self.spec()))
        issues = self.rejected(code="DUPLICATE_ID", path_prefix="$.specs[1].id")
        self.assertTrue(any("spec id" in detail for code, _, detail in issues if code == "DUPLICATE_ID"))

    def test_dangling_family_and_series_references_rejected(self):
        series_catalog = deepcopy(self.catalog)
        series_catalog["series"][0]["family_id"] = "FAM-MISSING"
        self.rejected(series_catalog, code="DANGLING_FAMILY_REF", path_prefix="$.series[0].family_id")
        spec_catalog = deepcopy(self.catalog)
        spec_catalog["specs"][0]["series_id"] = "SER-MISSING"
        self.rejected(spec_catalog, code="DANGLING_SERIES_REF", path_prefix="$.specs[0].series_id")

    def test_missing_evidence_rejected(self):
        no_object_evidence = deepcopy(self.catalog)
        del no_object_evidence["specs"][0]["evidence"]
        self.rejected(no_object_evidence, code="MISSING_FIELD", path_prefix="$.specs[0].evidence")

        empty_claim_evidence = deepcopy(self.catalog)
        empty_claim_evidence["specs"][0]["fields"]["nominal_diameter"]["evidence"] = []
        self.rejected(
            empty_claim_evidence,
            code="TOO_FEW_ITEMS",
            path_prefix="$.specs[0].fields.nominal_diameter.evidence",
        )

        empty_standard_evidence = deepcopy(self.catalog)
        empty_standard_evidence["standards"][0]["evidence"] = []
        self.rejected(
            empty_standard_evidence,
            code="TOO_FEW_ITEMS",
            path_prefix="$.standards[0].evidence",
        )

        dangling_evidence = deepcopy(self.catalog)
        dangling_evidence["specs"][0]["evidence"] = ["ev:missing"]
        self.rejected(
            dangling_evidence,
            code="DANGLING_EVIDENCE_REF",
            path_prefix="$.specs[0].evidence[0]",
        )

    def test_invalid_status_rejected(self):
        bad_object_status = deepcopy(self.catalog)
        bad_object_status["specs"][0]["status"] = "APPROVED"
        self.rejected(bad_object_status, code="SCHEMA_ENUM", path_prefix="$.specs[0].status")

        bad_claim_status = deepcopy(self.catalog)
        bad_claim_status["specs"][0]["fields"]["nominal_pressure"]["status"] = "READY"
        self.rejected(
            bad_claim_status,
            code="SCHEMA_ENUM",
            path_prefix="$.specs[0].fields.nominal_pressure.status",
        )

    def test_hold_cannot_be_promoted_to_confirmed(self):
        null_confirmed = deepcopy(self.catalog)
        null_confirmed["specs"][0]["fields"]["nominal_pressure"]["status"] = "CONFIRMED"
        self.rejected(
            null_confirmed,
            code="NULL_VALUE_REQUIRES_UNKNOWN_OR_HOLD",
            path_prefix="$.specs[0].fields.nominal_pressure.value",
        )

        overstated_spec = deepcopy(self.catalog)
        overstated_spec["specs"][0]["status"] = "CONFIRMED"
        self.rejected(overstated_spec, code="STATUS_OVERSTATED", path_prefix="$.specs[0].status")

        overstated_series = deepcopy(self.catalog)
        overstated_series["series"][0]["status"] = "CONFIRMED"
        self.rejected(
            overstated_series, code="STATUS_OVERSTATED", path_prefix="$.series[0].status"
        )

        filled_hold = deepcopy(self.catalog)
        filled_hold["specs"][0]["fields"]["nominal_pressure"].update(
            value="PN6", unit="MPa"
        )
        self.rejected(
            filled_hold,
            code="UNRESOLVED_VALUE_PRESENT",
            path_prefix="$.specs[0].fields.nominal_pressure.value",
        )

    def test_unknown_engineering_value_cannot_carry_guess(self):
        guessed_temperature = deepcopy(self.catalog)
        guessed_temperature["specs"][0]["fields"]["temperature_range"]["value"] = "-2..+50 °C"
        self.rejected(
            guessed_temperature,
            code="UNRESOLVED_VALUE_PRESENT",
            path_prefix="$.specs[0].fields.temperature_range.value",
        )

    def test_dangling_standard_reference_rejected(self):
        self.catalog["specs"][0]["standard_refs"] = ["STD-MISSING"]
        self.rejected(
            self.catalog,
            code="DANGLING_STANDARD_REF",
            path_prefix="$.specs[0].standard_refs[0]",
        )

    def test_evidence_file_path_and_digest_checked(self):
        missing_file = deepcopy(self.catalog)
        missing_file["evidence"][0]["path"] = "outputs/not-present-20261223.json"
        self.rejected(
            missing_file,
            code="EVIDENCE_PATH_MISSING",
            path_prefix="$.evidence[0].path",
        )

        wrong_digest = deepcopy(self.catalog)
        wrong_digest["evidence"][0]["sha256"] = "0" * 64
        self.rejected(
            wrong_digest,
            code="EVIDENCE_SHA256_MISMATCH",
            path_prefix="$.evidence[0].sha256",
        )

        absolute_path = deepcopy(self.catalog)
        absolute_path["evidence"][0]["path"] = "/etc/hosts"
        self.rejected(
            absolute_path,
            code="INVALID_EVIDENCE_PATH",
            path_prefix="$.evidence[0].path",
        )

    def test_cli_rejects_invalid_catalog_with_locatable_issue(self):
        self.catalog["specs"].append(deepcopy(self.spec()))
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / "catalog.json"
            bad.write_text(json.dumps(self.catalog, ensure_ascii=False), encoding="utf-8")
            run = run_cli(bad, "--root", ROOT)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("DUPLICATE_ID", run.stderr)
        self.assertIn("$.specs[1].id", run.stderr)
        self.assertNotIn("PRODUCT_CATALOG_VALID", run.stdout)


if __name__ == "__main__":
    unittest.main()
