"""Exercise typed changes with the existing isolated site fixture, never a real store."""
import copy
import json
import unittest
from datetime import date
from pathlib import Path

import test_ontology_patch as v1
import knowledge_fixture as fixture
import knowledge_schema as ks
import ontology_patch as patch
import promotion as promo
import relation_contract as rc

NAME = "predicate.has_substrate"
RULE = "fact.seat"
DEFINITION = dict(kind="definition", subject_type="Component", object_type="Material",
                  meaning="Material of the substrate", counterexample="Coating only")


def ref(record):
    return {k: record[k] for k in ("version", "digest")}


def assertion(record, **edits):
    term = dict(kind="assertion", subject="unit.seat", predicate=NAME, object="material.x",
                subject_type="Component", object_type="Material", definition_ref=ref(record))
    return {**term, **edits}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.v1 = v1.OntologyTests()
        self.v1.setUp()
        self.addCleanup(self.v1.doCleanups)
        self.data = self.v1.data
        self.root = self.v1.root
        self.conn = self.v1.conn

    def state(self):
        return promo.project_internal(self.conn)

    def plan(self, key, term, reopen=(), withdraw=False, **edits):
        self.v1.attempt += 1
        action = "SUPERSEDE" if key in self.state()["items"] else "ADD"
        item = self.data.official_item(canonical_key=key, ontology=term, proposed_action=action,
                                       recheck_after="2099-01-01", **edits)
        d = self.data.delta(items=[item], schema=rc.DELTA, usage="STUDY", test_only=False,
                            source_run=f"SIM-E2-REQ-001#R{self.v1.attempt}")
        result = self.data.propose(d, allow_synthetic=False)
        self.assertEqual(result["status"], "PENDING_REVIEW")
        pid = result["proposal_id"]
        self.data.approve(pid, review_ref=f"typed-{self.v1.attempt}")
        p = self.state()["proposals"][pid]
        packet = fixture.patch_for(self.root, p)
        packet.update(schema=rc.PATCH, reopen=sorted(reopen))
        change = packet["changes"]["KN-040"]
        if term["kind"] == "definition":
            packet["entities"] = {key: "Predicate", rc.META: "Class"}
            change.update(subject=key, predicate="IS_A", object=rc.META)
        else:
            packet["entities"] = dict(rc.bindings(term))
            change.update({k: term[k] for k in rc.TRIPLE})
            change["depends_on"] = {term["predicate"]: term["definition_ref"]}
        if withdraw:
            change.update(op="WITHDRAW", depends_on={})
        return p, packet

    def publish(self, key, term, **edits):
        p, packet = self.plan(key, term, **edits)
        fixture.finish(self.root, p, packet)
        with fixture.site(fixture.findings(self.root, self.conn, p), p):
            self.assertEqual(self.v1.apply(p)["status"], "APPLIED")
        return self.state()["items"][key]

    def reject(self, p, packet, code):
        with self.assertRaisesRegex(ValueError, code):
            patch.validate(packet, p, self.state(), self.root, promo.utc_today())


class Relations(Fixture):
    def test_change_definition_reopens_transitive_consumers_and_replay(self):
        self.v1.publish(self.v1.proposal("term.control", recheck_after="2099-01-01"))
        self.assertEqual(promo.current_store(self.state())["schema"], ks.STORE_SCHEMA_ID)
        first = self.publish(NAME, DEFINITION)
        seat = self.publish(RULE, assertion(first))
        self.v1.publish(self.v1.proposal("term.result", recheck_after="2099-01-01"),
                        depends_on={RULE: ref(seat)})
        changed = dict(DEFINITION, meaning="Substrate in the machined region only")
        p, packet = self.plan(NAME, changed, reopen=[RULE])
        self.reject(p, packet, "PATCH_IMPACT")
        second = self.publish(NAME, changed, reopen=[RULE, "term.result"])
        self.assertNotEqual(first["digest"], second["digest"])
        self.assertEqual(second["version"], 2)
        state = self.state()
        self.assertEqual(state["versions"][NAME][0]["ontology"], DEFINITION)
        self.assertEqual(state["items"]["term.result"]["status"], "STALE")
        export = promo.current_store(state)
        self.assertEqual(export["schema"], rc.STORE)
        self.assertEqual([x["canonical_key"] for x in export["items"]], [NAME, "term.control"])
        stale, packet = self.plan(RULE, assertion(first), reopen=["term.result"])
        self.reject(stale, packet, "PATCH_STALE_DEPENDENCY")
        new = self.publish(RULE, assertion(second), reopen=["term.result"])
        self.assertNotEqual(seat["digest"], new["digest"])
        self.assertTrue(promo.verify_store(self.state(), self.root)["ok"])
        self.assertEqual(self.state()["items"]["term.result"]["status"], "STALE")

    def test_real_binding_rejects_unregistered_and_patch_edits(self):
        term = assertion({"version": 1, "digest": "0"*64})
        p, packet = self.plan(RULE, term)
        fixture.finish(self.root, p, packet)
        self.v1.denied(p, "PATCH_UNREGISTERED_PREDICATE")
        definition = self.publish(NAME, DEFINITION)
        p, packet = self.plan(RULE, assertion(definition))
        fixture.finish(self.root, p, packet)
        path = fixture.findings(self.root, self.conn, p)
        packet["changes"]["KN-040"]["predicate"] = "predicate.other"
        (path.parent / "ontology-patch.json").write_text(json.dumps(packet))
        self.v1.denied(p, "RUN_PATCH_MISMATCH")

    def test_wrong_types_and_conflicting_live_id(self):
        definition = self.publish(NAME, DEFINITION)
        p, packet = self.plan(RULE, assertion(definition, object_type="Environment"))
        self.reject(p, packet, "PATCH_PREDICATE_DIRECTION")
        self.publish(RULE, assertion(definition))
        other = self.publish("predicate.in_medium", dict(DEFINITION, object_type="Environment",
                             meaning="Internal medium", counterexample="External atmosphere"))
        t = assertion(other, predicate="predicate.in_medium", object_type="Environment")
        p, packet = self.plan("fact.second", t)
        self.reject(p, packet, "PATCH_TYPE_CONFLICT")
        self.publish("fact.second", dict(t, object="environment.x"))

    def test_missing_pin_wrong_target_and_legacy_downgrade(self):
        definition = self.publish(NAME, DEFINITION)
        p, packet = self.plan(RULE, assertion(definition))
        for code, change in [("PATCH_DEFINITION_REF", dict(depends_on={})),
                             ("PATCH_ASSERTION_TARGET", dict(predicate="APPLIES_TO"))]:
            q = copy.deepcopy(packet)
            q["changes"]["KN-040"].update(change)
            self.reject(p, q, code)
        self.reject(p, dict(packet, schema="ontology-patch/1"), "PATCH_DELTA")
        packet["entities"]["unit.seat"] = "Material"
        self.reject(p, packet, "PATCH_ENTITY_TYPE")
        old = self.v1.proposal(NAME, proposed_action="SUPERSEDE", claim="Drop type")
        self.reject(old, fixture.patch_for(self.root, old), "PATCH_ONTOLOGY_DOWNGRADE")

    def test_withdrawal_and_unavailable_definition(self):
        d = self.publish(NAME, DEFINITION)
        self.publish(RULE, assertion(d))
        self.assertEqual(patch.unavailable(self.state(), date(2099, 1, 1)), {RULE, NAME})
        p, packet = self.plan(NAME, dict(DEFINITION, meaning="different"), withdraw=True, reopen=[RULE])
        self.reject(p, packet, "PATCH_WITHDRAW_SEMANTICS")
        gone = self.publish(NAME, DEFINITION, withdraw=True, reopen=[RULE], claim="Withdrawal")
        self.assertEqual(promo.current_store(self.state())["items"], [])
        p, packet = self.plan("fact.new", assertion(gone))
        self.reject(p, packet, "PATCH_STALE_DEPENDENCY")

    def test_versioned_shapes_and_synthetic_isolation(self):
        item = self.data.item(canonical_key=NAME, ontology=DEFINITION)
        d = self.data.delta(items=[item], schema=rc.DELTA)
        self.assertEqual(ks.validate_structure(d), [])
        self.assertEqual(self.data.propose(d)["status"], "BLOCKED")
        self.assertTrue(ks.validate_structure(dict(d, schema=ks.DELTA_SCHEMA_ID)))
        for bad in (None, {}, dict(DEFINITION, meaning="unknown"), dict(DEFINITION, foo=1),
                    dict(DEFINITION, counterexample=DEFINITION["meaning"])):
            self.assertTrue(ks.validate_structure(dict(d, items=[dict(item, ontology=bad)])))

    def test_json_schemas(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("optional jsonschema")
        def validator(kind):
            path = Path(__file__).resolve().parents[1] / "schema" / f"knowledge-{kind}.schema.json"
            schema = json.loads(path.read_bytes())
            Draft202012Validator.check_schema(schema)
            return Draft202012Validator(schema)
        delta, store = validator("delta"), validator("store")
        legacy = self.data.delta()
        delta.validate(legacy)
        self.assertFalse(delta.is_valid(dict(legacy, schema=rc.DELTA)))
        d = self.publish(NAME, DEFINITION)
        self.publish(RULE, assertion(d))
        for p in self.state()["proposals"].values():
            delta.validate(p["delta"])
            self.assertFalse(delta.is_valid(dict(p["delta"], schema=ks.DELTA_SCHEMA_ID)))
        export = promo.current_store(self.state())
        store.validate(export)
        self.assertFalse(store.is_valid(dict(export, schema=ks.STORE_SCHEMA_ID)))
