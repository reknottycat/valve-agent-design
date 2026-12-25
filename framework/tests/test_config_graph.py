"""Offline fan fixture. The files exercise byte identity only, without CAD."""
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
import config_graph
from config_graph import evaluate


def fan(root):
    nodes = {}

    def add(key, kind, evidence, config="rotor", **fields):
        nodes[key] = dict(id=key, kind=kind, config=config, status="CONFIRMED",
                          evidence=evidence, depends=[], **fields)

    def file(key, name):
        data = ("synthetic fan fixture " + name).encode()
        (root / name).write_bytes(data)
        add(key, "Evidence", [], config="", path=name,
            sha256=sha256(data).hexdigest(), locator="full file")
        return key

    assembly = file("assembly", "fan.sldasm")
    register = file("register", "fan.tsv")
    add("fan", "Product", [register], config="", name="Two-blade fan")
    add("rotor", "Configuration", [assembly], product="fan", scope="assembly",
        state="installed", mass_basis="dry", total_mass_kg="1.000000")
    for part, qty, mass, total in (("hub", 1, "0.750", "0.750"),
                                   ("blade", 2, "0.125", "0.250")):
        model = file(part + "-model", part + ".sldprt")
        native = file(part + "-native", part + ".slddrw")
        pdf = file(part + "-pdf", part + ".pdf")
        add(part, "PartRevision", [model], part=part.upper(), model=model,
            revision="B", state="installed", material="Aluminium",
            mass_basis="dry", unit_mass_kg=mass)
        target = dict(target=part, state="installed", model_sha256=nodes[model]["sha256"])
        for pos in range(1, qty + 1):
            name = f"{part}-{pos}"
            add(name, "AssemblyOccurrence", [assembly], **target, assembly=assembly,
                occurrence=name, quantity=1,
                transform=[1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0.])
        add(part + "-row", "BOMRow", [register], **target, qty=qty, unit="件",
            material="Aluminium", mass_basis="dry", unit_mass_kg=mass, total_mass_kg=total)
        view = part + "-view"
        add(view, "DrawingLink", [native, pdf], **target, drawing="D-" + part,
            revision="B", native=native, pdf=pdf, view="sheet1/front",
            references=[], uses=[])
        add(part + "-check", "ProcessInspectionLink", [register], **target,
            drawing_link=view, process="finish-" + part, inspection="inspect-" + part, uses=[])

    nodes["blade-view"]["references"].append(dict(drawing="D-hub", revision="B"))
    measure = dict(state="installed", unit="mm", datum="root", value="80.000")
    add("span", "Parameter", ["blade-native"], target="blade", feature="tip",
        quantity="length", aliases=["blade span"], **measure)
    for key in ("blade-view", "blade-check"):
        nodes[key]["uses"].append(dict(parameter="span", **measure))
    return dict(version=1, revision="FAN-B", nodes=list(nodes.values())), nodes


class ConfigGraphTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.graph, self.nodes = fan(self.root)

    def rejected(self, graph=None):
        issues, _ = evaluate(self.graph if graph is None else graph, self.root)
        self.assertTrue(issues, "invalid graph accepted")
        for code, node_id, detail in issues:
            self.assertTrue(all(isinstance(s, str) and s for s in (code, node_id, detail)))
        return {code for code, _, _ in issues}

    def test_installed_fan_and_reordered_input(self):
        original = deepcopy(self.graph)
        self.assertEqual(evaluate(self.graph, self.root), ([], {}))
        self.assertEqual(self.graph, original)
        self.graph["nodes"].reverse()
        self.assertEqual(evaluate(self.graph, self.root, previous=original), ([], {}))

    def test_hash_is_read_from_disk(self):
        (self.root / "blade.sldprt").write_bytes(b"replacement")
        self.assertIn("EVIDENCE_SHA256", self.rejected())

    def test_same_basename_two_verified_digests(self):
        directory = self.root / "earlier"
        directory.mkdir()
        data = b"earlier blade"
        (directory / "blade.sldprt").write_bytes(data)
        old = dict(self.nodes["blade-model"], id="earlier-model",
                   path="earlier/blade.sldprt", sha256=sha256(data).hexdigest())
        self.graph["nodes"].append(old)
        self.nodes["blade-check"]["evidence"].append(old["id"])
        self.assertIn("FILE_NAME_CONFLICT", self.rejected())

    def test_model_binding_of_each_consumer(self):
        for key in ("blade-1", "blade-row", "blade-view", "blade-check"):
            with self.subTest(node=key):
                graph = deepcopy(self.graph)
                node = next(n for n in graph["nodes"] if n["id"] == key)
                node["model_sha256"] = self.nodes["hub-model"]["sha256"]
                self.assertIn("TARGET_MODEL_SHA256", self.rejected(graph))

    def test_old_drawing_note(self):
        self.nodes["blade-view"]["references"][0]["revision"] = "A"
        self.assertIn("DRAWING_REFERENCE_REVISION", self.rejected())

    def test_process_targets_wrong_state(self):
        self.nodes["blade-check"]["state"] = "free"
        self.assertIn("TARGET_STATE", self.rejected())

    def test_consistent_local_state_cannot_override_installed_configuration(self):
        for state in ("trial", "free", "pre_hole"):
            with self.subTest(state=state):
                for node in self.graph["nodes"]:
                    if node["id"] == "blade" or node.get("target") == "blade":
                        node["state"] = state
                        for use in node.get("uses", []):
                            use["state"] = state
                self.assertIn("INCOMPATIBLE_CONFIGURATION_STATE", self.rejected())

    def test_unknown_revision_does_not_validate_a_matching_drawing_note(self):
        self.nodes["hub-view"]["revision"] = "UNKNOWN"
        self.nodes["blade-view"]["references"][0]["revision"] = "UNKNOWN"
        self.assertIn("UNRESOLVED_FIELD", self.rejected())

    def test_unknown_datum_cannot_be_copied_into_consumers(self):
        self.nodes["span"]["datum"] = "unknown"
        for key in ("blade-view", "blade-check"):
            self.nodes[key]["uses"][0]["datum"] = "unknown"
        self.assertIn("UNRESOLVED_FIELD", self.rejected())

    def test_process_links_to_wrong_part_drawing(self):
        self.nodes["blade-check"]["drawing_link"] = "hub-view"
        self.assertIn("PROCESS_DRAWING_MISMATCH", self.rejected())

    def test_count_follows_actual_instances(self):
        self.graph["nodes"].remove(self.nodes["blade-2"])
        self.assertIn("BOM_QUANTITY_MISMATCH", self.rejected())

    def test_standalone_must_not_count_in_assembly(self):
        self.nodes["rotor"]["scope"] = "standalone"
        self.assertIn("STANDALONE_SCOPE", self.rejected())

    def test_transform_must_not_rescale_a_part(self):
        self.nodes["blade-2"]["transform"][12] = 0.5
        self.assertIn("INVALID_TRANSFORM", self.rejected())

    def test_mass_tolerance_and_basis(self):
        self.nodes["rotor"]["total_mass_kg"] = "1.000001"
        self.assertEqual(evaluate(self.graph, self.root), ([], {}))
        self.nodes["rotor"]["total_mass_kg"] = "1.000002"
        self.assertIn("CONFIG_MASS_MISMATCH", self.rejected())
        self.nodes["rotor"]["total_mass_kg"] = "1.000000"
        self.nodes["blade-row"]["mass_basis"] = "wet"
        self.assertIn("MASS_BASIS_MISMATCH", self.rejected())

    def test_consistent_sum_cannot_hide_wrong_unit_mass(self):
        self.nodes["blade-row"].update(unit_mass_kg="0.126", total_mass_kg="0.252")
        self.nodes["rotor"]["total_mass_kg"] = "1.002"
        self.assertIn("BOM_UNIT_MASS_MISMATCH", self.rejected())

    def test_parameter_use_requires_same_state_unit_datum_and_value(self):
        for consumer in ("blade-view", "blade-check"):
            for field, bad, code in (("state", "free", "PARAMETER_STATE"),
                                     ("unit", "cm", "USE_UNIT"),
                                     ("datum", "axis", "USE_DATUM"),
                                     ("value", "80.0000001", "USE_VALUE")):
                with self.subTest(consumer=consumer, field=field):
                    graph = deepcopy(self.graph)
                    node = next(n for n in graph["nodes"] if n["id"] == consumer)
                    node["uses"][0][field] = bad
                    self.assertIn(code, self.rejected(graph))

    def test_new_datum_cannot_create_second_semantic_key(self):
        other = dict(self.nodes["span"], id="span2", datum="axis", aliases=[])
        self.graph["nodes"].append(other)
        self.assertIn("PARAMETER_DUPLICATE", self.rejected())

    def test_hold_blocks_the_affected_branch(self):
        before = deepcopy(self.graph)
        self.graph["nodes"].append(dict(
            id="balance", kind="Issue", config="rotor", status="HOLD",
            evidence=["register"], depends=[], affected=["span"], owner="design",
            disposition="verify span", reopen="new tip reading"))
        # A pre-existing HOLD must block even on initial intake, without a diff.
        initial, _ = evaluate(self.graph, self.root)
        self.assertIn("balance", {node_id for _, node_id, _ in initial})
        issues, stale = evaluate(self.graph, self.root, previous=before)
        self.assertTrue(issues)
        for target in ("blade-view", "blade-check"):
            self.assertEqual(stale[target], ["balance", "span", target])
        self.assertNotIn("hub-view", stale)

    def test_affected_part_cannot_verify_its_own_disposition(self):
        self.graph["nodes"].append(dict(
            id="balance", kind="Issue", config="rotor", status="CONFIRMED",
            evidence=["blade-model"], affected=["blade"], depends=["blade"],
            owner="design", disposition="pending", reopen="await independent review"))
        self.assertIn("ISSUE_DISPOSITION_UNVERIFIED", self.rejected())

    def test_revised_pdf_propagates_through_note_then_inspection(self):
        before = deepcopy(self.graph)
        data = b"corrected hub page"
        (self.root / "hub.pdf").write_bytes(data)
        self.nodes["hub-pdf"]["sha256"] = sha256(data).hexdigest()
        revised = deepcopy(self.graph)
        _, stale = evaluate(self.graph, self.root, previous=before)
        self.assertEqual(stale["blade-check"],
                         ["hub-pdf", "hub-view", "blade-view", "blade-check"])
        for unaffected in ("span", "blade-1", "hub-row", "blade-row"):
            self.assertNotIn(unaffected, stale)
        self.assertEqual(self.graph, revised)

    def test_duplicate_id_rejected_at_intake(self):
        self.graph["nodes"].append(deepcopy(self.nodes["blade"]))
        try:
            issues, _ = evaluate(self.graph, self.root)
        except ValueError:
            return
        self.assertTrue(issues)


class ConfigGraphEntryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.root = self.work / "released"
        self.root.mkdir()
        self.graph, self.nodes = fan(self.root)
        self.source = self.root / "configuration-graph.json"
        self.plan = self.root / "configuration-plan.tsv"
        self.write_graph()
        self.freeze_plan()
        self.frozen = self.plan.read_bytes()

    def write_graph(self):
        self.source.write_text(json.dumps(self.graph, ensure_ascii=False), encoding="utf-8")

    def freeze_plan(self):
        fields = ("id", "kind", "config", "target", "state", "unit")
        with self.plan.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(["revision", *fields, "digest"])
            for node in self.graph["nodes"]:
                writer.writerow(["FAN-B", *(node.get(k, "") for k in fields),
                                 config_graph.fingerprint(node)])

    def command(self, mismatch=None):
        self.write_graph()
        self.assertEqual(self.plan.read_bytes(), self.frozen)
        out = self.work / "report"
        run = subprocess.run(
            [sys.executable, "-IB", TOOLS / "engineering_workflow.py", "config-check",
             self.root, "--revision", "FAN-B", "--out", out],
            cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 2 if mismatch else 0, run.stdout + run.stderr)
        self.assertEqual(self.plan.read_bytes(), self.frozen)
        self.assertTrue((out / "status.tsv").is_file(), run.stdout + run.stderr)
        with (out / "status.tsv").open(encoding="utf-8-sig", newline="") as stream:
            status = list(csv.DictReader(stream, delimiter="\t"))
        self.assertCountEqual((s["id"] for s in status), (n["id"] for n in self.graph["nodes"]))
        self.assertEqual({s["transfer"] for s in status}, {"NO_TRANSFER"})
        effective = {s["id"]: s["effective"] for s in status}
        with (out / "issues.tsv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        if mismatch:
            self.assertIn(mismatch, {(r["code"], r["id"]) for r in rows})
            if mismatch[1] in effective:
                self.assertEqual(effective[mismatch[1]], "STALE")
            self.assertEqual(effective["hub-check"], "CONFIRMED")
        else:
            self.assertEqual(rows, [])
            self.assertEqual(set(effective.values()), {"CONFIRMED"})

    def test_cli_matches_frozen_plan(self):
        self.command()

    def test_cli_detects_omitted_inspection(self):
        self.graph["nodes"].remove(self.nodes["blade-check"])
        self.command(("MISSING_PLANNED_NODE", "blade-check"))

    def test_cli_detects_bom_counting_unit_change(self):
        self.nodes["blade-row"]["unit"] = "对"
        self.command(("PLAN_BINDING", "blade-row"))

    def test_cli_detects_consistently_rewritten_dimensions(self):
        self.nodes["span"]["value"] = "81"
        for key in ("blade-view", "blade-check"):
            self.nodes[key]["uses"][0]["value"] = "81"
        self.assertEqual(evaluate(self.graph, self.root), ([], {}))
        self.command(("PLAN_DRIFT", "span"))

    def test_nearby_graph_is_bound_by_the_attachment_alone(self):
        original = config_graph.intake([self.source], None)
        for name in ("hub.pdf", "fan.tsv"):
            with self.subTest(name=name):
                self.assertEqual(config_graph.intake([self.root / name], None), original)

    def test_explicit_plan_does_not_cover_unbound_business_files(self):
        for name in ("other.tsv", "other.pdf", "other.dwg"):
            with self.subTest(name=name):
                extra = self.root / name
                extra.write_bytes(b"not in controlled inventory")
                with self.assertRaisesRegex(ValueError, "UNBOUND_CONFIGURATION_INPUT"):
                    config_graph.intake([self.source, self.plan, extra], None)

    def test_ordinary_start_checks_nearby_graph_for_drawing(self):
        request = self.work / "request.md"
        request.write_text("核对风扇轮毂图纸", encoding="utf-8")
        extra = self.root / "other.dwg"
        extra.write_bytes(b"unlisted drawing")
        case = self.work / "job"
        run = subprocess.run(
            [sys.executable, "-IB", TOOLS / "engineering_workflow.py", "start",
             case, request, extra], cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("UNBOUND_CONFIGURATION_INPUT", run.stdout + run.stderr)
        self.assertFalse(case.exists())

    def pinned_case(self):
        case = self.work / "case"
        case.mkdir()
        pin = config_graph.intake([self.source], None)
        self.assertIsInstance(pin, str)
        self.assertTrue(pin.strip())
        (case / "configuration.pin").write_text(pin, encoding="utf-8")
        config_graph.recheck(case)
        return case

    def test_recheck_reads_the_pinned_files(self):
        case = self.pinned_case()
        (self.root / "blade.sldprt").write_bytes(b"unrecorded blade revision")
        with self.assertRaisesRegex(ValueError, "EVIDENCE_SHA256"):
            config_graph.recheck(case)

    def test_old_pin_rejects_new_self_consistent_snapshot(self):
        case = self.pinned_case()
        old = (case / "configuration.pin").read_text(encoding="utf-8")
        # Simulate an independently reissued plan at the same location.
        self.nodes["blade-row"]["unit"] = "对"
        self.write_graph()
        self.freeze_plan()
        current = config_graph.intake([self.source], None)
        self.assertNotEqual(current, old)
        with self.assertRaisesRegex(ValueError, "CONFIGURATION_PIN_DRIFT"):
            config_graph.recheck(case)
        (case / "configuration.pin").write_text(current, encoding="utf-8")
        config_graph.recheck(case)

    def test_previous_removed_node_not_blocked_but_impact_historical(self):
        self.graph["nodes"].append(dict(
            id="balance", kind="Issue", config="rotor", status="HOLD",
            evidence=["register"], depends=[], affected=["span"], owner="design",
            disposition="verify span", reopen="new tip reading"))
        previous_graph = deepcopy(self.graph)
        legacy = deepcopy(self.nodes["hub-view"])
        legacy.update(id="hub-legacy-view", view="legacy")
        previous_graph["nodes"].append(legacy)
        previous = self.work / "previous.json"
        previous.write_text(json.dumps(previous_graph, ensure_ascii=False), encoding="utf-8")

        data = b"corrected hub page"
        (self.root / "hub.pdf").write_bytes(data)
        self.nodes["hub-pdf"]["sha256"] = sha256(data).hexdigest()
        self.write_graph()
        self.freeze_plan()

        out = self.work / "report"
        run = subprocess.run(
            [sys.executable, "-IB", TOOLS / "engineering_workflow.py", "config-check",
             self.root, "--revision", "FAN-B", "--previous", previous, "--out", out],
            cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)

        def rows(name):
            with (out / name).open(encoding="utf-8-sig", newline="") as stream:
                return list(csv.DictReader(stream, delimiter="\t"))

        status = {row["id"]: row["effective"] for row in rows("status.tsv")}
        blocked = {row["id"]: row for row in rows("blocked.tsv")}
        impacted = {row["id"]: row for row in rows("impact.tsv")}
        expected = {
            "balance": "BLOCKED",
            "span": "BLOCKED",
            "hub-pdf": "STALE",
            "hub-view": "STALE",
            "blade-view": "STALE",
            "blade-check": "STALE",
        }
        self.assertEqual({key: status[key] for key in expected}, expected)
        self.assertNotIn("hub-legacy-view", blocked)
        self.assertEqual(impacted["hub-legacy-view"]["present"], "0")
        self.assertEqual(set(blocked), {key for key, value in status.items()
                                       if value in {"BLOCKED", "STALE"}})


if __name__ == "__main__":
    unittest.main()
