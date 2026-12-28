"""Exercise the candidate interface independently of any research branch checkout."""
import test_dynamic_relations as tests
from test_dynamic_relations import NAME, DEFINITION, assertion
import promotion as promo


class Drafts(tests.Fixture):
    def test_research_draft_has_no_write_or_approval(self):
        from draft_relation import draft
        spec = {k: v for k, v in DEFINITION.items() if k != "kind"}
        c = dict(subject="seat", predicate="基材", object="X", kind="input", evidence=["L1"],
                 scope="Demo", status="CANDIDATE", upstream=[])
        graph = dict(entities={"seat": "Component", "X": "Material"},
                     predicates={"基材": spec}, claims={"a": c})
        args = graph, "a", NAME, "unit.seat", "material.x"
        self.assertEqual(draft(*args)["status"], "REVIEW_DEFINITION")
        d = self.publish(NAME, DEFINITION)
        store = promo.current_store(self.state())
        before = promo.load_events(self.conn)
        result = draft(*args, store)
        self.assertEqual(result["ontology"], assertion(d))
        self.assertFalse(result["engineering_release"])
        spec["meaning"] = "Something else"
        with self.assertRaisesRegex(ValueError, "HOLD_DEFINITION_MISMATCH"):
            draft(*args, store)
        graph["claims"]["parent"] = dict(c, status="HOLD")
        c.update(kind="derived", upstream=["parent"])
        with self.assertRaisesRegex(ValueError, "HOLD_UPSTREAM"):
            draft(*args, store)
        c["status"] = "HOLD"
        with self.assertRaisesRegex(ValueError, "HOLD_CANDIDATE_REQUIRED"):
            draft(*args, store)
        self.assertEqual(before, promo.load_events(self.conn))

    def test_one_material_two_roles_survive_replay(self):
        a = self.publish(NAME, DEFINITION)
        coating = "predicate.has_coating"
        b = self.publish(coating, dict(DEFINITION, meaning="Coating only",
                                      counterexample="Material of the substrate"))
        self.publish("fact.seat", assertion(a))
        self.publish("fact.layer", assertion(b, predicate=coating))
        self.publish(NAME, dict(DEFINITION, meaning="Raw substrate"), reopen=["fact.seat"])
        visible = {i["canonical_key"]: i for i in promo.current_store(self.state())["items"]}
        self.assertNotIn("fact.seat", visible)
        self.assertEqual(visible["fact.layer"]["ontology"]["predicate"], coating)

    def test_distinct_promotes_and_inhibits(self):
        for role, opposite in [("promotes", "inhibits"), ("inhibits", "promotes")]:
            name = "predicate." + role
            term = dict(kind="definition", subject_type="Process", object_type="Mechanism",
                        meaning=role, counterexample=opposite)
            d = self.publish(name, term)
            value = assertion(d, predicate=name, subject_type="Process", object_type="Mechanism",
                              subject="process.a", object="mechanism.z")
            self.publish("fact." + role, value)
        facts = [i["ontology"] for i in promo.current_store(self.state())["items"]
                 if i["ontology"]["kind"] == "assertion"]
        self.assertEqual({i["predicate"] for i in facts}, {"predicate.promotes", "predicate.inhibits"})
