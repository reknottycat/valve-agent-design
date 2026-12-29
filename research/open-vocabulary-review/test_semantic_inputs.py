"""Public synthetic graph. Reuse the original field comparator and its review routes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from candidate import digest
from field_impact import compare_fields
from semantic_inputs import draft
from test_field_impact import sample


def packet():
    records, graph = sample()
    claims = graph["claims"]
    claims["calc"]["upstream"].append("z")
    claims["z"]["predicate"] = "operating rule"
    graph["predicates"]["operating rule"] = graph["predicates"].pop("spare")
    graph["entities"]["rule.limit"] = "Rule"
    graph["predicates"]["operating rule"]["object_type"] = "Rule"
    claims["z"]["object"] = "rule.limit"
    profile = draft(graph, records, digest(records))
    profile["slots"] = {
        "x": {"domain":{"quantity":"pressure","datum":"absolute"},
              "value":{"value":"1.6","unit":"MPa"}},
        "y": {"domain":{"choices":["M1","M2"]},"value":["M2"]},
        "z": {"axes":["x","y"], "rule":{"any":[
            {"x":{"lo":"0","hi":"16","unit":"bar","ends":"[]"},"y":["M1","M2"]}]}},
    }
    return records, graph, profile


class Integration(unittest.TestCase):
    def setUp(self):
        self.old = packet()
        self.new = deepcopy(self.old)
        self.rec, self.graph, self.new_profile = self.new
        self.c = self.graph["claims"]
        self.slots = self.new_profile["slots"]

    def compare(self, rebind=True):
        a,b,x = self.old
        y = self.new_profile
        if rebind:
            y.update(graph=digest(self.graph), sources=digest(self.rec))
        return compare_fields(a,b,digest(a), self.rec,self.graph,digest(self.rec), ["left","joint"],
                              semantics=((x,digest(x)),(y,digest(y))))

    def test_material_only_despite_unit_edit(self):
        self.c["x"]["object"] = "upper"
        self.slots["x"]["value"] = dict(value="16", unit="bar")
        self.c["z"]["scope"] = "M1 only"
        self.slots["z"]["rule"]["any"][0]["y"] = ["M1"]
        self.rec["sheet"] = "16 bar, M1 only"
        r = self.compare()
        self.assertEqual(r["reasons"], {"joint":["z"]})
        self.assertEqual(r["field_changes"]["z"]["event"],"CONDITION_CHANGED")
        for tag in ("before","after"):
            self.assertEqual(r["field_changes"]["z"]["paths"][tag], {"joint":["z","calc","r1"]})
        self.assertTrue(r["semantic_results"]["z"]["point_changed"])
        self.assertIs(r["semantic_results"]["x"]["equal"], True)
        self.assertEqual(r["pending"][0]["reason"],"SCOPE_REVIEW")
        self.assertFalse(r["engineering_release"])

    def test_annotation_change_cannot_prove_source_revision(self):
        self.slots["x"]["value"]["value"] = "1.5"
        r = self.compare()
        self.assertEqual(r["pending"][0]["reason"],"ANNOTATION_ONLY")
        self.assertTrue(r["requires_review"])

    def test_new_product_uses_same_graph_protocol(self):
        for records,graph,profile in (self.old,self.new):
            graph["entities"]["unit"] = "PowerModule"
            for p in graph["predicates"].values():
                if p["subject_type"] == "device":
                    p["subject_type"] = "PowerModule"
            spec = dict(quantity="local.energy",datum="rated",source="table:v1",
                        units={"local.Wh":"1","local.kWh":"1000"})
            profile["slots"]["x"] = dict(domain=spec,value=dict(value="1.6",unit="local.kWh"))
            profile["slots"]["y"] = dict(domain=dict(choices=["eco","boost"]),value=["boost"])
            profile["slots"]["z"]["rule"] = {"any":[dict(y=["boost"],
                x=dict(lo="0",hi="1600",unit="local.Wh",ends="[]"))]}
            profile["graph"] = digest(graph)
        self.slots["x"]["value"] = dict(value="1600",unit="local.Wh")
        self.c["x"]["object"] = "upper"
        self.slots["z"]["rule"]["any"][0]["y"] = ["eco"]
        self.rec["sheet"] = "eco only"
        r = self.compare()
        self.assertEqual(r["reasons"],{"joint":["z"]})
        self.assertIs(r["semantic_results"]["z"]["after"],False)
        self.slots["x"]["domain"]["units"]["local.kWh"] = "999"
        self.assertEqual(self.compare()["semantic_results"]["x"]["error"],"DOMAIN_CHANGED")

    def test_same_id_and_multiple_causes(self):
        self.rec["sheet"] = "revised"
        self.slots["x"]["value"]["value"] = "1.5"
        self.slots["z"]["rule"]["any"][0]["x"]["hi"] = "15"
        r = self.compare()
        self.assertEqual(r["reasons"], {"left":["x"],"joint":["x","z"]})
        self.assertIs(r["semantic_results"]["z"]["point_changed"],False)

    def test_no_silent_suppression_of_downstream_or_source(self):
        self.c["x"]["object"] = "upper"
        self.c["calc"]["object"] = "high"
        self.rec["sheet"] = "new source"
        self.slots["x"]["value"] = dict(value="1600",unit="kPa")
        r = self.compare()
        self.assertFalse(r["field_changes"])
        self.assertEqual({e["reason"] for e in r["pending"]},
                         {"OUTPUT_WITHOUT_CHANGED_INPUT","SOURCE_WITHOUT_FIELD_DIFF"})

    def test_scope_rewrite_and_missing_dependencies(self):
        self.c["z"]["scope"] = "rewritten"
        self.slots["z"]["rule"]["any"][0]["y"].reverse()
        r = self.compare()
        self.assertTrue(r["semantic_results"]["z"]["equal"])
        self.assertTrue(r["requires_review"])
        self.c["calc"]["upstream"].remove("x")
        r = self.compare()
        self.assertEqual(r["semantic_results"]["z"]["error"], "UNDECLARED_CONDITION_INPUT")
        self.assertIn("DEPENDENCIES_CHANGED", [x["reason"] for x in r["pending"]])

    def test_stale_graph_source_and_pin(self):
        self.rec["sheet"] = "new"
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.compare(False)
        self.rec["sheet"] = self.old[0]["sheet"]
        self.c["x"]["scope"] = "new"
        with self.assertRaisesRegex(ValueError, "STALE"):
            self.compare(False)
        from semantic_inputs import load_slots
        with self.assertRaisesRegex(ValueError,"SEMANTIC_PIN"):
            load_slots(self.new_profile,self.graph,digest(self.rec),"bad")
        del self.slots["x"]
        with self.assertRaisesRegex(ValueError,"SLOT_COVERAGE"):
            self.compare()

    def test_datum_change_missing_slot_or_unknown_member(self):
        self.slots["x"]["domain"]["datum"] = "gauge"
        r = self.compare()
        self.assertEqual(r["semantic_results"]["x"]["error"],"DOMAIN_CHANGED")
        self.assertEqual(r["semantic_results"]["z"]["equal"],"UNKNOWN")
        self.assertEqual(r["pending_only_subjects"],["joint","left"])
        self.slots["x"] = None
        self.slots["y"]["value"] = ["M3"]
        self.assertFalse(self.compare()["field_changes"])
        self.c["x"]["status"] = "WITHDRAWN"
        self.assertEqual(self.compare()["field_changes"]["x"]["event"], "WITHDRAWN")

    def test_draft_reuses_only_stable_fingerprints(self):
        a,b,x = self.old
        previous = (b,a,x,digest(x))
        self.c["x"]["object"] = "high"
        new = draft(self.graph,self.rec,digest(self.rec),previous)
        self.assertEqual(new["slots"], {"x":None,"y":x["slots"]["y"],"z":None})
        new["slots"]["y"]["value"].clear()
        self.assertEqual(x["slots"]["y"]["value"],["M2"])
        self.rec["sheet"] = "source revision"
        new = draft(self.graph,self.rec,digest(self.rec),previous)
        self.assertEqual(set(new["slots"].values()), {None})

    def test_cli_delta_and_full(self):
        self.c["x"]["object"] = "upper"
        self.slots["x"]["value"] = dict(value="16",unit="bar")
        expected = self.compare()
        with tempfile.TemporaryDirectory() as tmp:
            a,b,x = self.old
            def store(name,obj):
                f = Path(tmp)/name
                f.write_text(json.dumps(obj),encoding="utf-8")
                return str(f)
            old = store("records",a)
            for mode,g in [("--compare",self.graph),("--delta",dict(entities={},predicates={},
                                                                   claims={"x":self.c["x"]}))]:
                cmd = [sys.executable,"-IB",str(ROOT/"inspect_changes.py"),old,store("base",b),
                       "--subjects","joint","left","--pin",digest(a),mode,old,store("new",g),
                       "--new-pin",digest(a),"--semantics",store("v1",x),store("v2",self.new_profile),
                       "--semantic-pins",digest(x),digest(self.new_profile)]
                self.assertEqual(json.loads(subprocess.check_output(cmd)),expected)
